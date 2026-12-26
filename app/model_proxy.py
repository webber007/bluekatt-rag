"""Per-provider proxy settings for model chat traffic only."""

import json
import threading
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from . import auth
from .catalog import atomic_write
from .providers import provider_info

router = APIRouter(prefix="/api/settings/model-proxy", include_in_schema=False,
                   dependencies=[Depends(auth.require_permission("models"))])


class ProxySettings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    enabled: bool
    url: str = Field(max_length=2048)
    username: str = Field(default="", max_length=255)
    password: SecretStr | None = None


def proxy_url(raw: str) -> str:
    raw = raw.strip()
    try:
        # Reject credentials in the URL even when the parser would normalize them away.
        if not raw.isprintable() or any(c.isspace() or c in "\\@?#%" for c in raw):
            raise ValueError
        parts = urlsplit(raw)
        if (parts.scheme not in {"http", "https", "socks5"} or not parts.hostname
                or parts.path not in ("", "/") or parts.netloc.endswith(":")
                or parts.port == 0 or (parts.scheme == "socks5" and not parts.port)):
            raise ValueError
        url = httpx.URL(raw)
        if url.userinfo or not url.host:
            raise ValueError
        return str(url).rstrip("/")
    except (ValueError, httpx.InvalidURL):
        raise HTTPException(400, "invalid_proxy_url") from None


def prepare(body: ProxySettings, current: dict) -> dict:
    url = proxy_url(body.url) if body.url.strip() else ""
    username = body.username.strip()
    password = body.password.get_secret_value() if body.password is not None else ""
    if not url:
        if body.enabled or username or password:
            raise HTTPException(400, "invalid_proxy_url")
        return {}
    # A blank UI field can preserve a saved password only for the same destination,
    # account and provider. Removing the username removes its password as well.
    if body.password is None and url == current.get("url") and username == current.get("username"):
        password = current["password"]
    if (bool(username) != bool(password) or ":" in username
            or any(not c.isprintable() for c in username + password)
            or max(len(username.encode()), len(password.encode())) > 255):
        raise HTTPException(400, "invalid_proxy_credentials")
    return {"enabled": body.enabled, "url": url, "username": username, "password": password}


class ModelProxies:
    def __init__(self, root: Path):
        self.path = Path(root) / "config" / "model-proxy.json"
        self.lock = threading.Lock()
        self.providers = {key: item["name"] for key, item in provider_info("").items()}
        self.data = {}
        self.check_path()
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.path.exists():
            self.path.chmod(0o600)
            try:
                saved = json.loads(self.path.read_text(encoding="utf-8"))
                if not isinstance(saved, dict) or not saved.keys() <= self.providers.keys():
                    raise ValueError
                for key, value in saved.items():
                    self.data[key] = prepare(ProxySettings.model_validate(value), {})
            except (ValueError, HTTPException):
                raise ValueError("Invalid model proxy settings") from None

    def check_path(self):
        if self.path.is_symlink() or self.path.parent.is_symlink() or self.path.parent.parent.is_symlink():
            raise ValueError("Unsafe model proxy settings path")

    def public(self, provider_id):
        config = self.data.get(provider_id, {})
        return {"id": provider_id, "name": self.providers[provider_id], "enabled": config.get("enabled", False),
                "url": config.get("url", ""), "username": config.get("username", ""),
                "password_set": bool(config.get("password"))}

    def save(self, provider_id, body: ProxySettings):
        if provider_id not in self.providers:
            raise HTTPException(404, "unknown_provider")
        with self.lock:
            self.check_path()
            item = prepare(body, self.data.get(provider_id, {}))
            updated = self.data.copy()
            if item:
                updated[provider_id] = item
            else:
                updated.pop(provider_id, None)
            # atomic_write uses a private 0600 temporary file and an atomic rename.
            atomic_write(self.path, json.dumps(updated, ensure_ascii=False).encode())
            self.data = updated
            return self.public(provider_id)

    def get(self, provider_id) -> httpx.Proxy | None:
        item = self.data.get(provider_id)
        if not item or not item["enabled"]:
            return None
        credentials = (item["username"], item["password"]) if item["username"] else None
        return httpx.Proxy(item["url"], auth=credentials)


@router.get("")
def list_proxies(request: Request):
    proxies = request.app.state.proxies
    return {"providers": [proxies.public(key) for key in proxies.providers]}


@router.put("/{provider_id}")
def set_proxy(provider_id: str, body: ProxySettings, request: Request):
    return request.app.state.proxies.save(provider_id, body)
