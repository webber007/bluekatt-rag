"""The adapter must never borrow a credential from a different model service."""

import json
import os
import unittest
from unittest.mock import patch

import httpx
from fastapi import HTTPException

from app.deepseek import DeepSeekError, generate
from app.providers import provider_info, resolve_chat


DEFAULT = "deepseek-v4-flash"


def resolve(name, key="", model=None, endpoint_id=None):
    return resolve_chat(name, model, "Bearer " + key if key else "", DEFAULT, "default-key", endpoint_id)


class ProviderTests(unittest.IsolatedAsyncioTestCase):
    def test_default_is_deepseek_only(self):
        self.assertEqual(resolve("deepseek")["api_key"], "default-key")
        self.assertEqual(resolve("deepseek", "override")["api_key"], "override")
        for provider in ("openai", "qwen", "siliconflow"):
            with self.subTest(provider=provider), self.assertRaises(HTTPException) as raised:
                resolve(provider)
            self.assertEqual(raised.exception.status_code, 401)
        for provider, model in (("https://example.org", "any"), ("deepseek", " "),
                                ("openai", "bad\nmodel")):
            with self.assertRaises(HTTPException):
                resolve(provider, "test-key", model)

    def test_custom_endpoint_changes_invalidate_old_key(self):
        with patch.dict(os.environ, CUSTOM_BASE_URL="https://example.org/some-path/v1", CUSTOM_MODEL="demo"):
            info = provider_info(DEFAULT)["custom"]
            self.assertNotIn("some-path", json.dumps(info))
            with self.assertRaises(HTTPException):
                resolve("custom", "test-key")
            options = resolve("custom", endpoint_id=info["endpoint_id"])
            self.assertEqual(options["model"], "demo")
            self.assertEqual(options["api_key"], "")
            os.environ["CUSTOM_BASE_URL"] = "https://example.org/changed/v1"
            with self.assertRaises(HTTPException) as raised:
                resolve("custom", "test-key", endpoint_id=info["endpoint_id"])
            self.assertEqual(raised.exception.status_code, 409)
        for target in ("", "file:///tmp/not-a-model", "https://u:secret@test.example/v1",
                       "https://example.org/v1?key=secret", "http://bad:port"):
            with self.subTest(target=target), patch.dict(os.environ, CUSTOM_BASE_URL=target):
                self.assertFalse(provider_info(DEFAULT)["custom"]["origin"])
                with self.assertRaises(HTTPException):
                    resolve("custom", "test-key", "m")

    @patch.dict(os.environ, CUSTOM_BASE_URL="https://example.org/v1/", OLLAMA_BASE_URL="http://ollama:11434/v1")
    async def test_chat_endpoints(self):
        for provider, base in (
            ("openai", "https://api.openai.com/v1"),
            ("qwen", "https://dashscope.aliyuncs.com/compatible-mode/v1"),
            ("siliconflow", "https://api.siliconflow.cn/v1"),
            ("ollama", "http://ollama:11434/v1"),
            ("custom", "https://example.org/v1"),
        ):
            with self.subTest(provider=provider):
                def handler(request):
                    self.assertEqual(str(request.url), base + "/chat/completions")
                    if provider == "ollama":
                        self.assertNotIn("Authorization", request.headers)
                    else:
                        self.assertEqual(request.headers["Authorization"], "Bearer browser-key")
                    body = json.loads(request.content)
                    self.assertEqual(body["model"], "chosen")
                    self.assertNotIn("thinking", body)
                    self.assertNotIn("temperature", body)
                    self.assertTrue(body["stream"])
                    return httpx.Response(200, text='data: {"choices":[{"delta":{"content":"OK"}}]}\n\ndata: [DONE]\n\n')

                info = provider_info(DEFAULT)[provider]
                options = resolve(provider, "browser-key", "chosen", info["endpoint_id"])
                async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                    result = [s async for s in generate(client, **options, question="test", history=[], sources=[])]
                self.assertEqual(result, ["OK"])

    async def test_redirect_is_never_followed(self):
        def redirect(request):
            self.assertEqual(request.url.host, "api.openai.com")
            return httpx.Response(307, headers={"Location": "https://other.example/"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(redirect), follow_redirects=True) as client:
            with self.assertRaisesRegex(DeepSeekError, "OpenAI") as error:
                async for _ in generate(client, **resolve("openai", "test-key"),
                                        question="test", history=[], sources=[]):
                    self.fail("unexpected content")
            self.assertNotIn("test-key", str(error.exception))
