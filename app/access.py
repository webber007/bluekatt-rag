"""Local API keys. The full credential only leaves this module at creation."""

import hashlib
import re
import secrets
import sqlite3
import unicodedata
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


class AccessKeys:
    def __init__(self, root: Path):
        directory = Path(root) / "config"
        if directory.parent.is_symlink() or directory.is_symlink():
            raise ValueError("访问密钥目录不能是符号链接")
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = directory / "access.sqlite3"
        try:
            self.path.touch(mode=0o600, exist_ok=False)
        except FileExistsError:
            if self.path.is_symlink() or not self.path.is_file():
                raise ValueError("访问密钥数据库路径无效")
            if self.path.stat().st_mode & 0o077:
                self.path.chmod(0o600)
        with self._connection() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""
                CREATE TABLE IF NOT EXISTS access_keys (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL,
                    scope TEXT NOT NULL CHECK (scope IN ('read', 'chat', 'write')),
                    prefix TEXT NOT NULL, created_at TEXT NOT NULL,
                    digest BLOB NOT NULL UNIQUE
                )
            """)

            if "user_id" not in {row["name"] for row in db.execute("PRAGMA table_info(access_keys)")}:
                db.execute("ALTER TABLE access_keys ADD COLUMN user_id TEXT")
                db.execute("ALTER TABLE access_keys ADD COLUMN shared INTEGER NOT NULL DEFAULT 1")

    @contextmanager
    def _connection(self):
        # Use separate short-lived transactions on FastAPI's worker threads.
        if self.path.parent.is_symlink() or self.path.is_symlink():
            raise ValueError("访问密钥数据库不能是符号链接")
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.row_factory = sqlite3.Row
            yield db

    def list(self, user_id=None) -> list[dict]:
        with self._connection() as db:
            rows = db.execute("""SELECT id, name, scope, prefix, created_at FROM access_keys
                                 WHERE ? IS NULL OR user_id = ? ORDER BY rowid DESC""", (user_id, user_id))
            return [dict(row) for row in rows]

    def create(self, name: str, scope: str, user_id=None, shared=True) -> dict:
        name = unicodedata.normalize("NFC", name.strip()) if isinstance(name, str) else ""
        if not 1 <= len(name) <= 48 or not name.isprintable():
            raise ValueError("密钥名称需为 1 至 48 个字符，不能含有控制字符")
        if scope not in ("read", "chat", "write"):
            raise ValueError("密钥权限只能为 read、chat 或 write")
        key = "dw_" + secrets.token_urlsafe(32)
        info = {"id": str(uuid4()), "name": name, "scope": scope, "prefix": key[:11],
                "created_at": datetime.now(timezone.utc).isoformat()}
        with self._connection() as db:
            db.execute("""
                INSERT INTO access_keys (id, name, scope, prefix, created_at, digest, user_id, shared)
                VALUES (:id, :name, :scope, :prefix, :created_at, :digest, :user_id, :shared)
            """, {**info, "user_id": user_id, "shared": shared, "digest": hashlib.sha256(key.encode()).digest()})
        return {**info, "key": key}

    def revoke(self, id: str, user_id=None) -> None:
        with self._connection() as db:
            if not db.execute("DELETE FROM access_keys WHERE id = ? AND (? IS NULL OR user_id = ?)",
                              (str(id), user_id, user_id)).rowcount:
                raise LookupError("访问密钥不存在或已撤销")

    def identify(self, key: str) -> dict | None:
        if not isinstance(key, str) or not re.fullmatch(r"dw_[A-Za-z0-9_-]{43}", key):
            return None
        digest = hashlib.sha256(key.encode()).digest()
        with self._connection() as db:
            row = db.execute("""SELECT id, name, scope, prefix, user_id, shared FROM access_keys
                                WHERE digest = ?""", (digest,)).fetchone()
            return dict(row) if row else None

    def authenticate(self, key: str) -> str | None:
        row = self.identify(key)
        return row["scope"] if row else None

def resolve_key(state, token):
    key = state.access.identify(token)
    if not key:
        return None
    user = state.accounts.key_owner(key["user_id"])
    if not user:
        return None
    permissions = user["permissions"]
    if key["shared"]:
        if "api" not in permissions:
            return None
    elif "personal_api" not in permissions and "api" not in permissions:
        return None
    return user, key
