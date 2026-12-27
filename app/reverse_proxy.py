"""Trust TLS and client metadata only from the configured Nginx instance."""

import ipaddress
import os
import secrets

from starlette.datastructures import Headers
from starlette.responses import JSONResponse

PROXY_PREFIXES = ("x-bluekatt-", "x-blukatt-")
PROXY_HEADERS = {(prefix + suffix).encode("ascii") for prefix in PROXY_PREFIXES for suffix in ("proxy", "client")}


def deployment_env(name: str) -> str:
    """Read current settings first, falling back only for older installations."""
    return os.getenv(f"BLUEKATT_{name}", os.getenv(f"BLUKATT_{name}", ""))


class ReverseProxy:
    def __init__(self, app):
        self.app = app
        self.domain = deployment_env("DOMAIN").lower()
        self.token = deployment_env("PROXY_TOKEN").encode()
        if self.domain and len(self.token) < 32:
            raise ValueError("Configure the Nginx proxy token with the installer.")

    async def __call__(self, scope, receive, send):
        if self.domain and scope["type"] == "http":
            headers = Headers(scope=scope)
            # Never pair a proxy token with a potentially client-supplied IP
            # from the other header family. Reject duplicated headers too.
            prefixes = [p for p in PROXY_PREFIXES if p + "proxy" in headers or p + "client" in headers]
            expected = headers.get("host", "").lower() in (self.domain, self.domain + ":443")
            if prefixes or expected:
                try:
                    if not expected or len(prefixes) != 1:
                        raise ValueError
                    marker, = headers.getlist(prefixes[0] + "proxy")
                    client, = headers.getlist(prefixes[0] + "client")
                    if not secrets.compare_digest(marker.encode(), self.token):
                        raise ValueError
                    client = str(ipaddress.ip_address(client))
                except ValueError:
                    await JSONResponse({"detail": "invalid_proxy"}, 403)(scope, receive, send)
                    return
                scope = {**scope, "scheme": "https", "bluekatt_https": True, "client": (client, 0),
                         "headers": [(k, v) for k, v in scope["headers"] if k not in PROXY_HEADERS]}
        await self.app(scope, receive, send)
