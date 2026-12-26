"""Verify local proxy settings without opening network connections."""

import json
import os
import stat
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.main import app
from app.model_proxy import ModelProxies, ProxySettings


class ProxyTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.proxies = ModelProxies(self.root)
        self.config = dict(enabled=True, url="http://proxy.example.org:7890", username="operator",
                           password="temporary-test-password")

    def save(self, provider="deepseek", **changes):
        return self.proxies.save(provider, ProxySettings(**{**self.config, **changes}))

    def test_independent_settings_persist_and_clear(self):
        self.assertIsNone(self.proxies.get("deepseek"))
        public = self.save()
        self.assertTrue(public["password_set"])
        self.assertNotIn("password", public)
        self.assertNotIn(self.config["password"], json.dumps(public))
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(self.proxies.path.stat().st_mode), 0o600)
        self.save("ollama", url="socks5://127.0.0.1:1080", username="", password="")
        self.save("openai", url="https://[::1]:9443/")
        saved = ModelProxies(self.root)
        for key, scheme in [("deepseek", "http"), ("ollama", "socks5"), ("openai", "https")]:
            proxy = saved.get(key)
            self.assertIsInstance(proxy, httpx.Proxy)
            self.assertEqual(proxy.url.scheme, scheme)
            self.assertFalse(proxy.url.userinfo)
        self.assertIsNone(saved.get("custom"))
        self.assertIsNone(saved.get("ollama").auth)
        self.assertEqual(saved.get("deepseek").auth, ("operator", self.config["password"]))
        self.assertTrue(self.save(enabled=False, password=None)["password_set"])
        self.assertIsNone(self.proxies.get("deepseek"))
        self.save(password=None)
        self.assertEqual(self.proxies.get("deepseek").auth, ("operator", self.config["password"]))
        self.save(enabled=False, url="", username="", password="")
        self.assertIsNone(ModelProxies(self.root).get("deepseek"))
        self.assertNotIn("deepseek", json.loads(self.proxies.path.read_text()))

    def test_password_is_never_reused_after_destination_or_account_changes(self):
        self.save()
        for changes in ({"url": "https://proxy.example.org:7890"}, {"url": "http://proxy.example.org:8080"},
                        {"url": "http://other.example.org:7890"}, {"username": "bob"}, {"provider": "custom"}):
            with self.subTest(**changes), self.assertRaises(HTTPException) as exc:
                self.save(password=None, **changes)
            self.assertEqual(exc.exception.detail, "invalid_proxy_credentials")
        self.assertEqual(str(self.proxies.get("deepseek").url), self.config["url"])
        self.save(username="", password=None)
        self.assertIsNone(self.proxies.get("deepseek").auth)
        self.assertNotIn(self.config["password"], self.proxies.path.read_text())

    def test_reject_unsafe_urls_and_credentials(self):
        for url in ("", "not-a-url", "ftp://host", "http://", "http://a:0", "http://a:65536",
                    "socks5://host", "https://host/path", "http://name:secret@host", "http://host?token",
                    "http://host#secret", "http://bad host:8080", "http://host\\other", "http://host:%40",
                    "http://host\r\nInjected: test"):
            with self.subTest(url=url), self.assertRaises(HTTPException) as exc:
                self.save(url=url)
            self.assertEqual(exc.exception.detail, "invalid_proxy_url")
        for bad in ({"username": "a:b"}, {"username": ""}, {"password": "x\nheader"},
                    {"password": ""}, {"password": "a" * 256}):
            with self.subTest(**bad), self.assertRaises(HTTPException) as exc:
                self.save(**bad)
            self.assertEqual(exc.exception.detail, "invalid_proxy_credentials")
        with self.assertRaises(HTTPException):
            self.save("untrusted")
        self.assertFalse(self.proxies.path.exists())

    def test_permission_and_secret_redaction(self):
        self.enterContext(patch.object(app.state, "proxies", self.proxies, create=True))
        root = "/api/settings/model-proxy"
        endpoint = root + "/deepseek"
        client = TestClient(app, base_url="http://127.0.0.1:8000")
        self.addCleanup(client.close)
        actor = {"id": "test", "role": "user", "status": "active", "permissions": []}
        with patch.object(app.state, "accounts", create=True) as accounts:
            accounts.require_user.side_effect = HTTPException(401, "login_required")
            self.assertEqual(client.get(root).status_code, 401)
            accounts.require_user.side_effect = None
            accounts.require_user.return_value = actor
            self.assertEqual(client.get(root).status_code, 403)
            actor.update(role="admin", permissions=["users"])
            self.assertEqual(client.put(endpoint, json=self.config).status_code, 403)
            actor.update(permissions=["models"])
            result = client.put(endpoint, json=self.config).raise_for_status()
            self.assertTrue(result.json()["password_set"])
            settings = client.get(root).raise_for_status()
            self.assertIn(result.json(), settings.json()["providers"])
            self.assertEqual(settings.headers["cache-control"], "no-store")
            invalid = client.put(endpoint, json={**self.config, "extra": "invalid"})
            self.assertEqual(invalid.status_code, 422)
            for response in result, settings, invalid:
                self.assertNotIn(self.config["password"], response.text)
