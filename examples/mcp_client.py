"""Search local BlueKatt-Rag via the official MCP Python SDK (mcp==2.4.1)."""

import argparse
import asyncio
import json
import os
import re
import sys

import httpx2
from mcp.client import Client
from mcp.client.streamable_http import streamable_http_client


async def reject_redirect(response):
    # The MCP SDK can follow same-origin redirects even with follow_redirects=False.
    if response.is_redirect:
        raise RuntimeError("Unexpected MCP redirect")


async def search(query, library_id, key, port):
    url = f"http://127.0.0.1:{port}/mcp"
    async with httpx2.AsyncClient(
        headers={"Authorization": f"Bearer {key}"},
        trust_env=False, follow_redirects=False, timeout=60,
        event_hooks={"response": [reject_redirect]},
    ) as http:
        transport = streamable_http_client(url, http_client=http, terminate_on_close=False)
        async with Client(transport, read_timeout_seconds=60) as client:
            args = {"query": query}
            if library_id:
                args["library_id"] = library_id
            result = await client.call_tool("search", args)
    data = result.structured_content
    if result.is_error or not isinstance(data, dict) or not isinstance(data.get("matches"), list):
        raise RuntimeError("Invalid MCP search result")
    return data


def main():
    parser = argparse.ArgumentParser(description="Search a local BlueKatt-Rag library via MCP.")
    parser.add_argument("query")
    parser.add_argument("--library", help="Library ID (personal keys use the current library by default)")
    args = parser.parse_args()
    key = os.environ.get("BLUEKATT_API_KEY", os.environ.get("BLUKATT_API_KEY", "")).strip()
    port = os.environ.get("BLUEKATT_PORT", os.environ.get("BLUKATT_PORT", "8000"))
    if not re.fullmatch(r"dw_[A-Za-z0-9_-]{43}", key):
        parser.error("Set BLUEKATT_API_KEY to a BlueKatt-Rag developer key.")
    if not re.fullmatch(r"[0-9]{1,5}", port) or not 1 <= int(port) <= 65535:
        parser.error("BLUEKATT_PORT must be a local port between 1 and 65535.")
    if not args.query.strip() or len(args.query) > 4000:
        parser.error("Enter a query of 1 to 4000 characters.")
    try:
        data = asyncio.run(search(args.query, args.library, key, int(port)))
    except Exception:
        # SDK exceptions can include server messages. Keep credentials out of diagnostics.
        sys.exit("MCP search failed. Check Docker, BLUEKATT_PORT, BLUEKATT_API_KEY and the library ID.")
    print(json.dumps(data, ensure_ascii=False, indent=2).replace(key, "[redacted]"))


if __name__ == "__main__":
    main()
