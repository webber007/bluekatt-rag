"""Personal model credentials. The UI receives status only, never stored secrets."""

import os
import secrets
import stat
from tempfile import NamedTemporaryFile

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from . import auth

router = APIRouter(prefix="/api/settings/model-keys", include_in_schema=False,
                   dependencies=[Depends(auth.require_permission("chat"))])


class ModelKey(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    endpoint_id: str = Field(pattern=r"^[a-f0-9]{24}$")
    api_key: SecretStr = Field(min_length=1, max_length=4096)


def _cipher(accounts, db, *, create=False):
    path = accounts.path.with_name("model-keys.key")
    try:
        if path.parent.parent.is_symlink() or path.parent.is_symlink() or path.is_symlink():
            raise OSError("Unsafe model key path")
        # Writers hold BEGIN IMMEDIATE. Never generate a replacement key for a
        # restored database whose original deployment key is missing.
        if create and not path.exists():
            if db.execute("SELECT 1 FROM model_keys WHERE ciphertext IS NOT NULL LIMIT 1").fetchone():
                raise OSError("Deployment key missing")
            with NamedTemporaryFile(dir=path.parent, prefix=".model-keys-") as tmp:
                tmp.write(AESGCM.generate_key(bit_length=256))
                tmp.flush()
                os.fsync(tmp.fileno())
                # Publish the complete 0600 file without replacing an existing path.
                os.link(tmp.name, path)
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size != 32:
                raise OSError("Invalid deployment key")
            if info.st_mode & 0o077:
                os.fchmod(fd, 0o600)
            return AESGCM(os.read(fd, 32))
        finally:
            os.close(fd)
    except (OSError, ValueError):
        raise HTTPException(503, "model_key_unavailable") from None


def _context(user_id, provider, endpoint_id):
    # The legacy prefix is authenticated data in the v1 storage format. Keep it byte-for-byte stable.
    # These identifiers are a UUID, a server-defined provider ID and a hex digest.
    return f"blukatt-model-key-v1:{user_id}:{provider}:{endpoint_id}".encode("ascii")


def load_key(accounts: auth.Accounts, user_id: str, provider: str, endpoint_id: str) -> str:
    with accounts.connection() as db:
        row = db.execute("""
            SELECT ciphertext FROM model_keys
            WHERE user_id = ? AND provider = ? AND endpoint_id = ?
        """, (user_id, provider, endpoint_id)).fetchone()
        if row is None or row["ciphertext"] is None:
            return ""
        data = row["ciphertext"]
        try:
            raw = _cipher(accounts, db).decrypt(data[:12], data[12:], _context(user_id, provider, endpoint_id))
            return raw.decode("ascii")
        except (InvalidTag, ValueError, TypeError):
            raise HTTPException(503, "model_key_unavailable") from None


@router.get("")
def statuses(request: Request):
    user_id = auth.require_user(request)["id"]
    with request.app.state.accounts.connection() as db:
        rows = db.execute("""
            SELECT provider, endpoint_id, ciphertext IS NOT NULL AS saved
            FROM model_keys WHERE user_id = ?
        """, (user_id,))
        return {r["provider"]: {"saved": bool(r["saved"]), "endpoint_id": r["endpoint_id"]} for r in rows}


def _update(request: Request, provider: str, body: ModelKey | None):
    accounts = request.app.state.accounts
    workspace = request.app.state.workspace
    with accounts.connection(write=True) as db:
        # A previous login may have expired or been revoked while parsing the body.
        actor = accounts.current(db, request)
        if "chat" not in actor["permissions"]:
            raise HTTPException(403, "permission_denied")
        current = workspace.providers.get(provider)
        if not current or current["auth"] == "none":
            raise HTTPException(400, "invalid_model_key")
        endpoint_id = current["endpoint_id"]
        ciphertext = None
        if body is not None:
            if not current["origin"] or not any(m["provider"] == provider for m in workspace.models):
                raise HTTPException(403, "model_not_allowed")
            if body.endpoint_id != endpoint_id:
                raise HTTPException(409, "model_endpoint_changed")
            key = body.api_key.get_secret_value()
            if not key.isascii() or not key.isprintable() or " " in key or key.startswith("dw_"):
                raise HTTPException(400, "invalid_model_key")
            nonce = secrets.token_bytes(12)
            aad = _context(actor["id"], provider, endpoint_id)
            ciphertext = nonce + _cipher(accounts, db, create=True).encrypt(nonce, key.encode("ascii"), aad)
        # A null record remembers explicit clears across legacy browsers.
        db.execute("""
            INSERT INTO model_keys(user_id, provider, endpoint_id, ciphertext) VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id, provider) DO UPDATE
            SET endpoint_id = excluded.endpoint_id, ciphertext = excluded.ciphertext
        """, (actor["id"], provider, endpoint_id, ciphertext))
    return {"saved": ciphertext is not None, "endpoint_id": endpoint_id}


@router.put("/{provider}")
def save(provider: str, body: ModelKey, request: Request):
    return _update(request, provider, body)


@router.delete("/{provider}")
def clear(provider: str, request: Request):
    return _update(request, provider, None)
