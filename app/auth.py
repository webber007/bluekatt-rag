"""Local accounts, registration review and web permissions. API keys are independent."""

import hashlib
import json
import re
import secrets
import sqlite3
import time
import unicodedata
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from .reverse_proxy import deployment_env

LIFETIME = 7 * 86400
MAX_FAILURES = 8
MAX_REGISTRATIONS = 5
WINDOW = 60
CODE_LIFETIME = 600
CODE_ATTEMPTS = 5
VERIFICATION_LIFETIME = 3600
DOCUMENT_RIGHTS = ("search", "upload", "edit", "delete")
LibraryGrants = dict[str, list[Literal["search", "upload", "edit", "delete"]]]
USER_PERMISSIONS = ("create_library", "chat", "search", "upload", "edit", "delete", "personal_api")
PERMISSIONS = USER_PERMISSIONS + ("libraries", "models", "branding", "users", "api", "usage")
PUBLIC = frozenset("/api/auth/" + path for path in ("session", "setup", "login", "register", "verify", "resend"))
router = APIRouter(prefix="/api", include_in_schema=False)


def local_setup(request: Request, token: str):
    # A hostname controlled by another site can resolve to loopback. Restrict
    # first enrollment to explicit local origins, even before any cookie exists.
    host = request.headers.get("host", "")
    expected = deployment_env("SETUP_TOKEN")
    if (request.scope.get("bluekatt_https") and len(expected) >= 32
            and expected != deployment_env("PROXY_TOKEN")
            and secrets.compare_digest(token.encode(), expected.encode())):
        return
    if not re.fullmatch(r"(?:127\.0\.0\.1|localhost|\[::1\])(?::[0-9]{1,5})?", host, re.I):
        raise HTTPException(403, "local_setup_only")


def require_user(request: Request):
    # The middleware authenticates before FastAPI parses any document body.
    # Fail closed if a deployment's URL prefix bypassed the middleware guard.
    actor = getattr(request.state, "administrator", None)
    if not actor or actor["status"] != "active":
        raise HTTPException(401, "login_required")
    return actor


def require_admin(request: Request):
    actor = require_user(request)
    if actor["role"] != "admin":
        raise HTTPException(403, "permission_denied")
    return actor


def require_permission(name: str):
    if name not in PERMISSIONS:
        raise ValueError(f"Unknown permission {name}")

    def check(request: Request):
        actor = require_user(request) if name in USER_PERMISSIONS else require_admin(request)
        if name not in actor["permissions"]:
            raise HTTPException(403, "permission_denied")
        return actor

    return check


private = APIRouter(prefix="/api", include_in_schema=False, dependencies=[Depends(require_user)])


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str
    password: str


class FirstModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    provider: str = Field(min_length=1, max_length=32)
    model: str = Field(min_length=1, max_length=160)
    custom_base_url: str | None = Field(default=None, max_length=2048)


class FirstWorkspace(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(default="", max_length=48)
    avatar: str = Field(default="", max_length=2_800_000)
    language: Literal["zh", "en"] = "zh"
    model: FirstModel | None = None


class Setup(Credentials):
    setup_token: str = Field(default="", max_length=128)
    workspace: FirstWorkspace | None = None


class Registration(Credentials):
    email: str


class ResendCode(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str
    password: str


class Verification(ResendCode):
    code: str


class AddAccount(Credentials):
    # Clients predating registration used this route to add a full administrator.
    library_grants: LibraryGrants | None = None
    role: Literal["admin", "user"] = "admin"
    permissions: list[str] | None = None


class ReviewAccount(BaseModel):
    model_config = ConfigDict(extra="forbid")
    library_grants: LibraryGrants | None = None
    role: Literal["admin", "user"]
    permissions: list[str]
    status: Literal["active", "rejected"]


class ChangePassword(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str
    password: str


def username(value: str) -> str:
    name = unicodedata.normalize("NFKC", value.strip())
    if not 2 <= len(name) <= 32 or any(
        not (c.isalpha() or c.isdecimal() or c in "._-") for c in name
    ):
        raise HTTPException(400, "invalid_username")
    return name


def email_address(raw: str) -> str:
    try:
        return validate_email(raw.strip(), check_deliverability=False, allow_smtputf8=False).ascii_email
    except EmailNotValidError as exc:
        raise HTTPException(400, "invalid_email") from exc


def registration_mode(request: Request) -> str:
    mail = getattr(request.app.state, "mail", None)
    return "email" if mail and mail.mode() == "email" else "approval"


def password_digest(password: str, salt: bytes) -> bytes:
    if not 10 <= len(password) <= 128 or not password.strip():
        raise HTTPException(400, "invalid_password")
    return hashlib.scrypt(password.encode(), salt=salt, n=32768, r=8, p=3, maxmem=64 << 20)


def profile(row: sqlite3.Row) -> dict:
    grants = json.loads(row["library_grants"]) if row["library_grants"] else None
    return {**({"library_grants": grants} if grants is not None else {}),
            "id": row["id"], "username": row["username"], "owner": bool(row["owner"]),
            "role": row["role"], "status": row["status"], "email": row["email"],
            "permissions": list(PERMISSIONS) if row["owner"] else row["permissions"].split()}


def account_grants(request, actor, body, target=None):
    grants = body.library_grants
    if target and "library_grants" not in body.model_fields_set:
        grants = target.get("library_grants")
    if grants is None or body.role != "user":
        return None, grant(actor, body.role, body.permissions)
    if not set(grants).issubset(request.app.state.catalog.libs):
        raise HTTPException(400, "library_not_allowed")
    requested = [p for p in body.permissions or [] if p not in DOCUMENT_RIGHTS]
    requested.extend(p for p in DOCUMENT_RIGHTS if any(p in rights for rights in grants.values()))
    return grants, grant(actor, body.role, requested)


def grant(actor: dict, role: str, requested: list[str] | None) -> list[str]:
    allowed = PERMISSIONS if role == "admin" else USER_PERMISSIONS
    if requested is None:
        requested = list(PERMISSIONS) if role == "admin" else ["chat", "search", "personal_api"]
    if not set(requested).issubset(allowed):
        raise HTTPException(400, "invalid_permissions")
    if not set(requested).issubset(actor["permissions"]):
        raise HTTPException(403, "permission_denied")
    return [name for name in allowed if name in requested]


def check_limit(db, client: str, maximum: int) -> int:
    now = int(time.time())
    db.execute("DELETE FROM attempts WHERE expires <= ?", (now,))
    attempts = db.execute("SELECT * FROM attempts WHERE client = ?", (client,)).fetchone()
    if attempts and attempts["failures"] >= maximum:
        delay = attempts["expires"] - now
        raise HTTPException(429, "too_many_attempts", headers={"Retry-After": str(delay)})
    return now + WINDOW


def record_attempt(db, client: str, expires: int):
    db.execute("""INSERT INTO attempts VALUES (?, 1, ?)
                  ON CONFLICT(client) DO UPDATE SET failures = failures + 1""", (client, expires))


def cookie_name(request: Request) -> str:
    # Browsers otherwise share a cookie across independently deployed ports.
    return f"damiao_session_{request.url.port or (443 if request.url.scheme == 'https' else 80)}"


def token_digest(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def presented(request: Request) -> bytes:
    return token_digest(request.cookies.get(cookie_name(request), ""))


class Accounts:
    def __init__(self, root: Path):
        directory = Path(root) / "config"
        if directory.parent.is_symlink() or directory.is_symlink():
            raise ValueError("Unsafe account directory")
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = directory / "auth.sqlite3"
        try:
            self.path.touch(mode=0o600, exist_ok=False)
        except FileExistsError:
            if self.path.is_symlink() or not self.path.is_file():
                raise ValueError("Unsafe account database")
            if self.path.stat().st_mode & 0o077:
                self.path.chmod(0o600)
        with self.connection() as db:
            db.executescript("""
                BEGIN IMMEDIATE;
                CREATE TABLE IF NOT EXISTS admins (
                    id TEXT PRIMARY KEY, username TEXT NOT NULL, canonical TEXT NOT NULL UNIQUE,
                    owner INTEGER NOT NULL, salt BLOB NOT NULL, password BLOB NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS one_owner ON admins(owner) WHERE owner = 1;
                CREATE TABLE IF NOT EXISTS sessions (
                    digest BLOB PRIMARY KEY, admin TEXT NOT NULL REFERENCES admins(id) ON DELETE CASCADE,
                    expires INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS model_keys (
                    user_id TEXT NOT NULL REFERENCES admins(id) ON DELETE CASCADE,
                    provider TEXT NOT NULL, endpoint_id TEXT NOT NULL, ciphertext BLOB,
                    PRIMARY KEY (user_id, provider)
                );
                CREATE TABLE IF NOT EXISTS attempts (
                    client TEXT PRIMARY KEY, failures INTEGER NOT NULL, expires INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS verifications (
                    email TEXT PRIMARY KEY COLLATE NOCASE, username TEXT NOT NULL, canonical TEXT NOT NULL UNIQUE,
                    salt BLOB NOT NULL, password BLOB NOT NULL, requested INTEGER NOT NULL,
                    code_digest BLOB, remaining INTEGER NOT NULL
                );
            """)
            # Keep legacy IDs, password hashes and sessions. Only pre-existing accounts
            # receive administrative access during this one-time, atomic migration.
            columns = {row["name"] for row in db.execute("PRAGMA table_info(admins)")}
            if "library_grants" not in columns:
                db.execute("ALTER TABLE admins ADD COLUMN library_grants TEXT")
            if "role" not in columns:
                db.execute("ALTER TABLE admins ADD COLUMN role TEXT NOT NULL DEFAULT 'user' "
                           "CHECK (role IN ('admin', 'user'))")
                db.execute("ALTER TABLE admins ADD COLUMN status TEXT NOT NULL DEFAULT 'pending' "
                           "CHECK (status IN ('pending', 'active', 'rejected'))")
                db.execute("ALTER TABLE admins ADD COLUMN permissions TEXT NOT NULL DEFAULT ''")
                db.execute("UPDATE admins SET role = 'admin', status = 'active', permissions = ?",
                           (" ".join(PERMISSIONS),))
            if "theme" not in columns:
                db.execute("ALTER TABLE admins ADD COLUMN theme TEXT NOT NULL DEFAULT 'light' "
                           "CHECK (theme IN ('light', 'dark'))")
            if "email" not in columns:
                db.execute("ALTER TABLE admins ADD COLUMN email TEXT NOT NULL COLLATE NOCASE DEFAULT ''")
                db.execute("CREATE UNIQUE INDEX one_email ON admins(email) WHERE email <> ''")
            db.execute("DELETE FROM verifications WHERE requested <= ?", (int(time.time()) - VERIFICATION_LIFETIME,))

    def clear_verifications(self):
        with self.connection(write=True) as db:
            db.execute("DELETE FROM verifications")

    @contextmanager
    def connection(self, write=False):
        if self.path.parent.is_symlink() or self.path.is_symlink() or not self.path.is_file():
            raise HTTPException(503, "auth_unavailable")
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            if write:
                # Serialize first setup, credential checks and revocation. This also
                # bounds scrypt memory use when requests arrive concurrently.
                db.execute("BEGIN IMMEDIATE")
            yield db

    @staticmethod
    def current(db, request: Request, optional=False):
        row = db.execute("""
            SELECT id, username, owner, role, status, permissions, email, library_grants
            FROM admins JOIN sessions ON admins.id = sessions.admin
            WHERE sessions.digest = ? AND sessions.expires > ? AND status = 'active'
        """, (presented(request), int(time.time()))).fetchone()
        # Older tabs can send the legacy header until reloaded. Reject ambiguous identities.
        expected = request.headers.getlist("X-BlueKatt-User") + request.headers.getlist("X-Damiao-User")
        if row and (not expected or expected == [row["id"]]):
            return profile(row)
        if optional and not expected:
            return None
        raise HTTPException(401, "login_required")

    def key_owner(self, user_id):
        # Legacy keys were issued for the whole installation before accounts existed.
        with self.connection() as db:
            row = (db.execute("SELECT * FROM admins WHERE id = ?", (user_id,)).fetchone() if user_id else
                   db.execute("SELECT * FROM admins WHERE owner = 1").fetchone())
            return profile(row) if row and row["status"] == "active" else None

    def require_user(self, request: Request):
        with self.connection() as db:
            return self.current(db, request)

    @staticmethod
    def enroll(db, body: Credentials, *, owner=False, role="user", status="active", permissions=(), email=""):
        name = username(body.username)
        if email and db.execute("SELECT 1 FROM admins WHERE email = ?", (email,)).fetchone():
            raise HTTPException(409, "email_taken")
        salt = secrets.token_bytes(16)
        secret = password_digest(body.password, salt)
        account_id = str(uuid4())
        try:
            db.execute("""INSERT INTO admins
                          (id, username, canonical, owner, salt, password, role, status, permissions, email)
                          VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                       (account_id, name, name.casefold(), owner, salt, secret, role, status, " ".join(permissions), email))
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, "username_taken") from exc
        return profile(db.execute("SELECT * FROM admins WHERE id = ?", (account_id,)).fetchone())

    @staticmethod
    def verify(db, request: Request, name: str, password: str, error: str):
        client = request.client.host if request.client else "local"
        expires = check_limit(db, client, MAX_FAILURES)
        canonical = unicodedata.normalize("NFKC", name.strip()).casefold()
        row = db.execute("SELECT * FROM admins WHERE canonical = ?", (canonical,)).fetchone()
        if not row and registration_mode(request) == "email":
            row = db.execute("""SELECT salt, password, 'unverified' AS status FROM verifications
                                WHERE canonical = ? AND requested > ?""",
                             (canonical, int(time.time()) - VERIFICATION_LIFETIME)).fetchone()
        # Use identical work for unknown usernames. Never persist the submitted name.
        salt = row["salt"] if row else secrets.token_bytes(16)
        if 10 <= len(password) <= 128 and password.strip():
            candidate = password_digest(password, salt)
            if row and secrets.compare_digest(candidate, row["password"]):
                if row["status"] != "active":
                    raise HTTPException(403, {"pending": "pending_approval", "rejected": "registration_rejected",
                                              "unverified": "unverified_email"}[row["status"]])
                db.execute("DELETE FROM attempts WHERE client = ?", (client,))
                return profile(row)
        record_attempt(db, client, expires)
        db.commit()  # Keep the failed attempt despite the HTTP error.
        raise HTTPException(400, error)

    @staticmethod
    def sign_in(db, request: Request, response: Response, user: dict):
        now = int(time.time())
        token = secrets.token_urlsafe(32)
        db.execute("DELETE FROM sessions WHERE digest = ? OR expires <= ?", (presented(request), now))
        db.execute("INSERT INTO sessions VALUES (?, ?, ?)", (token_digest(token), user["id"], now + LIFETIME))
        response.set_cookie(cookie_name(request), token, max_age=LIFETIME, path="/api",
                            secure=request.url.scheme == "https", httponly=True, samesite="strict")
        return {"initialized": True, "user": user, "registration_mode": registration_mode(request)}


@router.get("/auth/session")
def session(request: Request):
    accounts = request.app.state.accounts
    with accounts.connection() as db:
        ready = db.execute("SELECT 1 FROM admins LIMIT 1").fetchone() is not None
        user = accounts.current(db, request, optional=True)
        result = {"initialized": ready, "user": user, "registration_mode": registration_mode(request)}
        if user:
            result["theme"] = db.execute("SELECT theme FROM admins WHERE id = ?", (user["id"],)).fetchone()["theme"]
        return result


class ThemePreference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    theme: Literal["light", "dark"]


@private.put("/auth/theme")
def change_theme(body: ThemePreference, request: Request):
    accounts = request.app.state.accounts
    with accounts.connection(write=True) as db:
        user = accounts.current(db, request)
        db.execute("UPDATE admins SET theme = ? WHERE id = ?", (body.theme, user["id"]))
    return body


@router.post("/auth/setup")
def setup(body: Setup, request: Request, response: Response):
    local_setup(request, body.setup_token)
    accounts = request.app.state.accounts
    with accounts.connection(write=True) as db:
        if db.execute("SELECT 1 FROM admins LIMIT 1").fetchone():
            raise HTTPException(409, "already_initialized")
        user = accounts.enroll(db, body, owner=True, role="admin", permissions=PERMISSIONS)
        result = accounts.sign_in(db, request, response, user)
        if body.workspace is not None:
            result["setup_model"] = request.app.state.workspace.initialize(body.workspace)
        return result


def signup_limit(db, request: Request):
    client = "register:" + (request.client.host if request.client else "local")
    record_attempt(db, client, check_limit(db, client, MAX_REGISTRATIONS))
    db.execute("DELETE FROM verifications WHERE requested <= ?", (int(time.time()) - VERIFICATION_LIFETIME,))


def require_email_mode(request: Request):
    if registration_mode(request) != "email":
        raise HTTPException(409, "registration_mode_changed")


def deliver_code(request: Request, address: str, password: str, salt: bytes, requested: int, *, first: bool):
    # Never hold SQLite's writer lock during SMTP. A reservation cannot be used
    # until delivery succeeds, and a late delivery cannot replace a newer code.
    accounts = request.app.state.accounts
    code = f"{secrets.randbelow(1_000_000):06d}"
    digest = password_digest(password, salt + code.encode())
    identity = (address, salt, requested)
    try:
        request.app.state.mail.send_code(address, code)
    except HTTPException:
        with accounts.connection(write=True) as db:
            if first:
                db.execute("DELETE FROM verifications WHERE email = ? AND salt = ? AND requested = ?", identity)
            else:
                db.execute("""UPDATE verifications SET requested = requested - ?
                              WHERE email = ? AND salt = ? AND requested = ?""", (WINDOW, *identity))
        raise
    with accounts.connection(write=True) as db:
        require_email_mode(request)
        saved = db.execute("""UPDATE verifications SET code_digest = ?
                              WHERE email = ? AND salt = ? AND requested = ?""", (digest, *identity))
        if not saved.rowcount:
            raise HTTPException(409, "registration_mode_changed")
    return {"status": "unverified"}


@router.post("/auth/register", status_code=201)
def register(body: Registration, request: Request):
    accounts = request.app.state.accounts
    with accounts.connection(write=True) as db:
        if not db.execute("SELECT 1 FROM admins WHERE owner = 1").fetchone():
            raise HTTPException(409, "setup_required")
        signup_limit(db, request)
        try:
            address = email_address(body.email)
            if registration_mode(request) == "approval":
                accounts.enroll(db, body, status="pending", email=address)
                return {"status": "pending"}
            name = username(body.username)
            if db.execute("""SELECT 1 FROM admins WHERE email = ?
                             UNION ALL SELECT 1 FROM verifications WHERE email = ?""", (address, address)).fetchone():
                raise HTTPException(409, "email_taken")
            if db.execute("""SELECT 1 FROM admins WHERE canonical = ?
                             UNION ALL SELECT 1 FROM verifications WHERE canonical = ?""",
                          (name.casefold(), name.casefold())).fetchone():
                raise HTTPException(409, "username_taken")
            requested = int(time.time())
            salt = secrets.token_bytes(16)
            secret = password_digest(body.password, salt)
            db.execute("""INSERT INTO verifications
                           (email, username, canonical, salt, password, requested, remaining)
                           VALUES (?, ?, ?, ?, ?, ?, ?)""",
                       (address, name, name.casefold(), salt, secret, requested, CODE_ATTEMPTS))
        except HTTPException:
            db.commit()  # Failed submissions also count toward this independent limit.
            raise
    return deliver_code(request, address, body.password, salt, requested, first=True)


def pending_verification(db, body: ResendCode, request: Request):
    require_email_mode(request)
    address = email_address(body.email)
    client = "verify:" + (request.client.host if request.client else "local")
    expires = check_limit(db, client, MAX_FAILURES)
    row = db.execute("SELECT * FROM verifications WHERE email = ? AND requested > ?",
                     (address, int(time.time()) - VERIFICATION_LIFETIME)).fetchone()
    # Bind both actions to the original password. Possession of the mailbox alone
    # must never activate a signup submitted by someone else.
    salt = row["salt"] if row else secrets.token_bytes(16)
    candidate = password_digest(body.password, salt)
    if not row or not secrets.compare_digest(candidate, row["password"]):
        record_attempt(db, client, expires)
        db.commit()
        raise HTTPException(400, "invalid_credentials")
    return row


@router.post("/auth/resend")
def resend(body: ResendCode, request: Request):
    with request.app.state.accounts.connection(write=True) as db:
        row = pending_verification(db, body, request)
        now = int(time.time())
        delay = row["requested"] + WINDOW - now
        if delay > 0:
            raise HTTPException(429, "too_many_attempts", headers={"Retry-After": str(delay)})
        signup_limit(db, request)
        db.execute("UPDATE verifications SET requested = ?, code_digest = NULL, remaining = ? WHERE email = ?",
                   (now, CODE_ATTEMPTS, row["email"]))
    return deliver_code(request, row["email"], body.password, row["salt"], now, first=False)


@router.post("/auth/verify")
def verify_email(body: Verification, request: Request):
    accounts = request.app.state.accounts
    with accounts.connection(write=True) as db:
        row = pending_verification(db, body, request)
        if not row["code_digest"] or row["requested"] + CODE_LIFETIME <= int(time.time()):
            raise HTTPException(400, "code_expired")
        if row["remaining"] <= 0:
            raise HTTPException(429, "code_expired")
        if not re.fullmatch("[0-9]{6}", body.code) or not secrets.compare_digest(
            password_digest(body.password, row["salt"] + body.code.encode()), row["code_digest"]
        ):
            db.execute("UPDATE verifications SET remaining = remaining - 1 WHERE email = ?", (row["email"],))
            db.commit()
            raise HTTPException(400, "invalid_code")
        require_email_mode(request)
        credentials = Credentials(username=row["username"], password=body.password)
        accounts.enroll(db, credentials, email=row["email"], permissions=("chat", "search", "personal_api"))
        db.execute("DELETE FROM verifications WHERE email = ?", (row["email"],))
    return {"status": "active"}


@router.post("/auth/login")
def login(body: Credentials, request: Request, response: Response):
    accounts = request.app.state.accounts
    with accounts.connection(write=True) as db:
        user = accounts.verify(db, request, body.username, body.password, "invalid_credentials")
        return accounts.sign_in(db, request, response, user)


@private.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response):
    with request.app.state.accounts.connection(write=True) as db:
        db.execute("DELETE FROM sessions WHERE digest = ?", (presented(request),))
    response.delete_cookie(cookie_name(request), path="/api", secure=request.url.scheme == "https",
                           httponly=True, samesite="strict")


@private.post("/auth/password")
def change_password(body: ChangePassword, request: Request, response: Response):
    accounts = request.app.state.accounts
    with accounts.connection(write=True) as db:
        user = accounts.current(db, request)
        accounts.verify(db, request, user["username"], body.current_password, "incorrect_password")
        salt = secrets.token_bytes(16)
        secret = password_digest(body.password, salt)
        db.execute("UPDATE admins SET salt = ?, password = ? WHERE id = ?", (salt, secret, user["id"]))
        db.execute("DELETE FROM sessions WHERE admin = ?", (user["id"],))
        return accounts.sign_in(db, request, response, user)


def manager(db, request: Request) -> dict:
    # Check in the same transaction as the account change. A manager may have
    # been demoted after the middleware first authenticated the request.
    actor = Accounts.current(db, request)
    if actor["role"] != "admin" or "users" not in actor["permissions"]:
        raise HTTPException(403, "permission_denied")
    return actor


def editable_account(db, actor: dict, account_id: str) -> dict:
    row = db.execute("SELECT * FROM admins WHERE id = ?", (account_id,)).fetchone()
    if not row:
        raise HTTPException(404, "admin_not_found")
    if row["owner"] or actor["id"] == account_id:
        raise HTTPException(403, "protected_admin")
    target = profile(row)
    if not set(target["permissions"]).issubset(actor["permissions"]):
        raise HTTPException(403, "permission_denied")
    return target


@private.get("/admins")
def admins(request: Request):
    with request.app.state.accounts.connection() as db:
        manager(db, request)
        return [profile(row) for row in db.execute(
            "SELECT id, username, owner, role, status, permissions, email, library_grants FROM admins ORDER BY rowid"
        )]


@private.post("/admins", status_code=201)
def add_admin(body: AddAccount, request: Request):
    accounts = request.app.state.accounts
    with accounts.connection(write=True) as db:
        actor = manager(db, request)
        grants, permissions = account_grants(request, actor, body)
        person = accounts.enroll(db, body, role=body.role, permissions=permissions)
        if grants is not None:
            db.execute("UPDATE admins SET library_grants=? WHERE id=?", (json.dumps(grants), person["id"]))
            person["library_grants"] = grants
        return person


@private.patch("/admins/{admin_id}")
def review_account(admin_id: UUID, body: ReviewAccount, request: Request):
    with request.app.state.accounts.connection(write=True) as db:
        actor = manager(db, request)
        target = editable_account(db, actor, str(admin_id))
        grants, permissions = account_grants(request, actor, body, target)
        updated = {**target, "role": body.role, "status": body.status, "permissions": permissions}
        updated.pop("library_grants", None)
        if grants is not None:
            updated["library_grants"] = grants
        if updated != target:
            db.execute("UPDATE admins SET library_grants=? WHERE id=?", (json.dumps(grants), target["id"]))
            db.execute("UPDATE admins SET role = ?, status = ?, permissions = ? WHERE id = ?",
                       (body.role, body.status, " ".join(permissions), target["id"]))
            db.execute("DELETE FROM sessions WHERE admin = ?", (target["id"],))
        return updated


@private.delete("/admins/{admin_id}", status_code=204)
def remove_admin(admin_id: UUID, request: Request):
    accounts = request.app.state.accounts
    with accounts.connection(write=True) as db:
        actor = manager(db, request)
        target = editable_account(db, actor, str(admin_id))
        db.execute("DELETE FROM admins WHERE id = ?", (target["id"],))
