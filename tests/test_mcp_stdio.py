"""Check framing and HTTP translation without real credentials or network I/O."""

import io
import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch


EXAMPLE = Path(__file__).resolve().parents[1] / "examples/mcp_stdio.py"
if EXAMPLE.is_file():
    from examples import mcp_stdio


@unittest.skipUnless(EXAMPLE.is_file(), "mount examples/ to test the optional bridge")
class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.key = "dw_" + "x" * 43
        self.enterContext(patch.dict(os.environ, {"BLUEKATT_API_KEY": self.key, "BLUEKATT_PORT": "18000"}))
        self.http = self.enterContext(patch.object(mcp_stdio, "HTTPConnection"))
        self.connection = self.http.return_value
        self.bridge = mcp_stdio.Bridge()

    def test_legacy_settings_are_only_used_when_new_names_are_absent(self):
        legacy = {"BLUKATT_API_KEY": self.key, "BLUKATT_PORT": "18001"}
        with patch.dict(os.environ, legacy, clear=True):
            bridge = mcp_stdio.Bridge()
            self.assertEqual((bridge.key, bridge.port), (self.key, 18001))
            os.environ.update(BLUEKATT_API_KEY="dw_" + "y" * 43, BLUEKATT_PORT="18002")
            bridge = mcp_stdio.Bridge()
            self.assertEqual((bridge.key, bridge.port), (os.environ["BLUEKATT_API_KEY"], 18002))
            os.environ["BLUEKATT_API_KEY"] = ""
            with self.assertRaises(ValueError):
                mcp_stdio.Bridge()

    def exchange(self, method, params, result):
        message = {"jsonrpc": "2.0", "id": 0, "method": method, "params": params}
        reply = {"jsonrpc": "2.0", "id": 0, "result": result}
        self.connection.getresponse.return_value = self.response(200, reply)
        body = json.dumps(message).encode()
        self.assertEqual(self.bridge.handle(body), reply)
        self.http.assert_called_with("127.0.0.1", 18000, timeout=60)
        verb, path, payload, headers = self.connection.request.call_args.args
        self.assertEqual((verb, path, payload), ("POST", "/mcp", body))
        self.assertEqual(headers["Authorization"], "Bearer " + self.key)
        return headers

    @staticmethod
    def response(status, body):
        response = io.BytesIO(json.dumps(body, indent=2).encode())
        response.status = status
        return response

    def test_legacy_version_negotiation(self):
        init = self.exchange("initialize", {"protocolVersion": "2025-11-25"},
                             {"protocolVersion": "2025-06-18"})
        self.assertNotIn("MCP-Protocol-Version", init)
        headers = self.exchange("tools/list", {}, {"tools": []})
        self.assertEqual(headers["MCP-Protocol-Version"], "2025-06-18")

    def test_modern_routing(self):
        meta = {"io.modelcontextprotocol/protocolVersion": "2026-07-28"}
        headers = self.exchange("server/discover", {"_meta": meta}, {})
        self.assertEqual(headers["Mcp-Method"], "server/discover")
        self.assertEqual(headers["MCP-Protocol-Version"], "2026-07-28")
        self.assertNotIn("Mcp-Name", headers)
        params = {"_meta": meta, "name": "search", "arguments": {"question": "借书"}}
        headers = self.exchange("tools/call", params, {"content": []})
        self.assertEqual(headers["Mcp-Name"], "search")
        self.assertEqual(headers["Mcp-Method"], "tools/call")
        params["name"] = "找书\r\nInjected: test"
        header = self.exchange("tools/call", params, {})["Mcp-Name"]
        self.assertRegex(header, r"^=\?base64\?[a-zA-Z0-9+/=]+\?=$")

    def test_only_one_line_per_request_and_no_notification_reply(self):
        data = (b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n'
                b'{"jsonrpc":"2.0","method":"tools/list","id":"a"}\n')
        reply = {"jsonrpc": "2.0", "id": "a", "result": {"text": "第一行\n第二行"}}
        self.connection.getresponse.side_effect = [self.response(202, None), self.response(200, reply)]
        with patch("sys.stdin") as stdin, patch("sys.stdout", new_callable=io.StringIO) as stdout:
            stdin.buffer = io.BytesIO(data)
            mcp_stdio.main()
            self.assertEqual([json.loads(line) for line in stdout.getvalue().splitlines()], [reply])
        self.assertEqual(self.connection.close.call_count, 2)

    def test_reject_bad_settings_and_hide_failure_details(self):
        for name, value in (("BLUEKATT_PORT", "8000/path"), ("BLUEKATT_PORT", "65536"),
                            ("BLUEKATT_API_KEY", "sk-local-model-key"), ("BLUEKATT_API_KEY", "")):
            with patch.dict(os.environ, {name: value}), self.assertRaises(ValueError):
                mcp_stdio.Bridge()
        self.assertEqual(self.bridge.handle(b"bad JSON")["error"]["code"], -32700)
        self.assertEqual(self.bridge.handle(b"[]")["error"]["code"], -32600)
        self.http.assert_not_called()
        response = {"jsonrpc": "2.0", "id": 1, "error": {"message": self.key, "code": -32601}}
        self.connection.getresponse.side_effect = [
            self.response(401, response), self.response(307, response), self.response(200, response),
            OSError(self.key),
        ]
        for _ in range(4):
            reply = self.bridge.handle(b'{"jsonrpc":"2.0","id":1,"method":"tools/list"}')
            self.assertEqual(reply["id"], 1)
            self.assertIn("error", reply)
            self.assertNotIn(self.key, json.dumps(reply))
        self.assertEqual(self.http.call_count, 4)
