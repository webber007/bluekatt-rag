"""Connect a stdio-only MCP client to BlueKatt-Rag's stateless JSON endpoint.

Launch with Python 3.10+ and BLUEKATT_API_KEY in the environment. The optional
BLUEKATT_PORT selects a different local Compose port. No packages are required.
"""

import base64
import json
import os
import re
import sys
from http.client import HTTPConnection, HTTPException


def error(request_id, message, code=-32000):
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def name_header(value):
    # MCP encodes names that are not plain HTTP header values, including
    # values that already resemble the Base64 sentinel.
    if (value.isascii() and value.isprintable() and value == value.strip()
            and not (value.startswith("=?base64?") and value.endswith("?="))):
        return value
    return "=?base64?" + base64.b64encode(value.encode()).decode("ascii") + "?="


class Bridge:
    def __init__(self):
        self.key = os.environ.get("BLUEKATT_API_KEY", os.environ.get("BLUKATT_API_KEY", "")).strip()
        port = os.environ.get("BLUEKATT_PORT", os.environ.get("BLUKATT_PORT", "8000"))
        if not re.fullmatch(r"dw_[A-Za-z0-9_-]{43}", self.key):
            raise ValueError("Set BLUEKATT_API_KEY to a BlueKatt-Rag developer key.")
        if not re.fullmatch("[0-9]{1,5}", port) or not 1 <= int(port) <= 65535:
            raise ValueError("BLUEKATT_PORT must be a local port between 1 and 65535.")
        self.port = int(port)
        self.version = None

    def handle(self, line):
        try:
            msg = json.loads(line.decode("utf-8"))
        except (ValueError, RecursionError):
            return error(None, "Invalid JSON", -32700)
        if (not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0"
                or not isinstance(msg.get("method"), str)
                or ("id" in msg and type(msg["id"]) not in (str, int))):
            return error(None, "Invalid JSON-RPC request", -32600)
        try:
            reply = self.forward(msg, line)
        except (OSError, HTTPException):
            reply = error(msg.get("id"), "Cannot reach BlueKatt-Rag. Check Docker and BLUEKATT_PORT.")
        except (ValueError, RecursionError):
            reply = error(msg.get("id"), "Invalid MCP message.")
        # Notifications have no JSON-RPC response, even on a failed POST.
        return reply if "id" in msg else None

    def forward(self, msg, line):
        request_id = msg.get("id")
        method = msg["method"]
        params = msg.get("params", {})
        if not isinstance(params, dict) or not isinstance(params.get("_meta", {}), dict):
            return error(request_id, "Invalid MCP parameters", -32602)
        headers = {
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
            "Authorization": "Bearer " + self.key,
        }
        # Modern clients send per-request metadata. Older clients negotiate
        # once in the initialize exchange and reuse the returned version.
        version = params.get("_meta", {}).get("io.modelcontextprotocol/protocolVersion")
        if version is not None:
            if not method.isascii() or not method.isprintable():
                return error(request_id, "Invalid MCP method", -32600)
            headers["Mcp-Method"] = method
            if method in ("tools/call", "prompts/get", "resources/read"):
                name = params.get("uri" if method == "resources/read" else "name")
                if not isinstance(name, str):
                    return error(request_id, "Missing MCP name or URI", -32602)
                headers["Mcp-Name"] = name_header(name)
        elif method != "initialize":
            version = self.version
        if version is not None:
            if not isinstance(version, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", version):
                return error(request_id, "Invalid MCP protocol version", -32602)
            headers["MCP-Protocol-Version"] = version

        # The target is fixed. Never follow redirects or inherit proxy settings.
        connection = HTTPConnection("127.0.0.1", self.port, timeout=60)
        try:
            connection.request("POST", "/mcp", line, headers)
            response = connection.getresponse()
            if "id" not in msg:
                return None
            if response.status != 200:
                reason = {401: "Check BLUEKATT_API_KEY.", 403: "Check key permissions."}
                return error(request_id, f"BlueKatt-Rag HTTP {response.status}. "
                             + reason.get(response.status, "Check the local MCP service."))
            reply = json.load(response)
        finally:
            connection.close()
        if (not isinstance(reply, dict) or reply.get("jsonrpc") != "2.0"
                or reply.get("id") != request_id):
            return error(request_id, "Invalid BlueKatt-Rag response.")
        if "error" in reply:
            detail = reply["error"]
            code = detail.get("code") if isinstance(detail, dict) else None
            return error(request_id, "BlueKatt-Rag rejected the request.", code if type(code) is int else -32000)
        if not isinstance(reply.get("result"), dict):
            return error(request_id, "Missing BlueKatt-Rag result.")
        if method == "initialize":
            self.version = reply["result"].get("protocolVersion")
        return reply


def main():
    try:
        bridge = Bridge()
    except ValueError as exc:
        sys.exit(str(exc))
    for line in sys.stdin.buffer:
        if not line.strip():
            continue
        reply = bridge.handle(line)
        if reply is not None:
            # ASCII escapes keep each message on one UTF-8 line on every OS.
            print(json.dumps(reply, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
