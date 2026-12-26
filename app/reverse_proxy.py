"""Trust TLS and client metadata only from the configured Nginx instance."""

import ipaddress
import os
import secrets

from starlette.datastructures import Headers
from starlette.responses import JSONResponse


class ReverseProxy:
    def __init__(self, app):
        self.app = app
        self.domain = os.getenv("BLUKATT_DOMAIN", "").lower()
        self.token = os.getenv("BLUKATT_PROXY_TOKEN", "").encode()
        if self.domain and len(self.token) < 32:
            raise ValueError("Configure the Nginx proxy token with the installer.")

    async def __call__(self, scope, receive, send):
        if self.domain and scope["type"] == "http":
            headers = Headers(scope=scope)
            marker = headers.get("x-blukatt-proxy", "")
            expected = headers.get("host", "").lower() in (self.domain, self.domain + ":443")
            if marker or expected:
                try:
                    if not expected or not secrets.compare_digest(marker.encode(), self.token):
                        raise ValueError
                    client = str(ipaddress.ip_address(headers.get("x-blukatt-client", "")))
                except ValueError:
                    await JSONResponse({"detail": "invalid_proxy"}, 403)(scope, receive, send)
                    return
                scope = {**scope, "scheme": "https", "blukatt_https": True, "client": (client, 0),
                         "headers": [(k, v) for k, v in scope["headers"] if not k.startswith(b"x-blukatt-")]}
        await self.app(scope, receive, send)
