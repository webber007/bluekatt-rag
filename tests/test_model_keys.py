"""Exercise account-scoped model credentials using disposable accounts and a fake chat."""

import os
import stat
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from uuid import uuid4

from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.access import AccessKeys
from app.auth import Accounts
from app.catalog import Catalog
from app.main import app
from app.model_keys import load_key
from app.usage import Usage
from app.workspace import Workspace


class ModelKeyTests(unittest.TestCase):
    root = "/api/settings/model-keys"
    route = root + "/deepseek"

    def setUp(self):
        self.data = Path(self.enterContext(TemporaryDirectory()))
        self.accounts = Accounts(self.data)
        self.master = self.accounts.path.with_name("model-keys.key")
        self.workspace = Workspace(Catalog(self.data, Mock()), "deepseek-v4-flash")
        self.enterContext(patch.object(app.state, "accounts", self.accounts, create=True))
        self.enterContext(patch.object(app.state, "workspace", self.workspace, create=True))
        self.enterContext(patch.object(app.state, "mail", Mock(mode=lambda: "approval"), create=True))
        self.provider = self.workspace.providers["deepseek"]["endpoint_id"]
        self.secret = uuid4().hex
        self.payload = {"api_key": self.secret, "endpoint_id": self.provider}
        self.credentials = {"username": "Owner", "password": uuid4().hex}
        self.client = self.browser()
        setup = self.client.post("/api/auth/setup", json=self.credentials).raise_for_status()
        self.user = setup.json()["user"]["id"]

    def browser(self):
        client = TestClient(app, base_url="http://127.0.0.1:8000")
        self.addCleanup(client.close)
        return client

    def member(self, username, permissions):
        credentials = {"username": username, "password": uuid4().hex}
        response = self.client.post("/api/admins", json=dict(credentials, role="user", permissions=permissions))
        client = self.browser()
        client.post("/api/auth/login", json=credentials).raise_for_status()
        return client, response.raise_for_status().json()["id"]

    def test_persists_across_restart_and_browser_change_until_cleared(self):
        self.assertEqual(self.client.get(self.root).json(), {})
        expected = {"saved": True, "endpoint_id": self.provider}
        result = self.client.put(self.route, json=self.payload).raise_for_status()
        self.assertEqual(result.json(), expected)
        self.assertEqual(result.headers["cache-control"], "no-store")
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(self.master.stat().st_mode), 0o600)
        self.assertNotIn(self.secret.encode(), self.accounts.path.read_bytes())
        self.assertNotIn(self.master.read_bytes(), self.accounts.path.read_bytes())
        self.client.post("/api/auth/logout").raise_for_status()
        restarted = Accounts(self.data)
        with patch.object(app.state, "accounts", restarted):
            another = self.browser()
            another.post("/api/auth/login", json=self.credentials).raise_for_status()
            self.assertEqual(another.get(self.root).json(), {"deepseek": expected})
            self.assertEqual(load_key(restarted, self.user, "deepseek", self.provider), self.secret)
            self.assertEqual(another.delete(self.route).json(), dict(expected, saved=False))
        self.assertEqual(load_key(self.accounts, self.user, "deepseek", self.provider), "")
        self.client.post("/api/auth/login", json=self.credentials).raise_for_status()
        self.assertEqual(self.client.get(self.root).json(), {"deepseek": dict(expected, saved=False)})

    def test_concurrent_first_save_isolated_accounts_and_cascade(self):
        other, other_id = self.member("Writer", ["chat"])
        new_key = uuid4().hex
        with ThreadPoolExecutor(max_workers=2) as workers:
            first = workers.submit(self.client.put, self.route, json=self.payload)
            second = workers.submit(other.put, self.route, json=dict(self.payload, api_key=new_key))
            for future in (first, second):
                future.result().raise_for_status()
        self.assertEqual(load_key(self.accounts, self.user, "deepseek", self.provider), self.secret)
        self.assertEqual(load_key(self.accounts, other_id, "deepseek", self.provider), new_key)
        self.assertEqual(load_key(self.accounts, other_id, "openai", self.provider), "")
        self.client.delete("/api/admins/" + other_id).raise_for_status()
        self.assertEqual(load_key(self.accounts, other_id, "deepseek", self.provider), "")
        self.assertEqual(load_key(self.accounts, self.user, "deepseek", self.provider), self.secret)

    def test_session_permissions_and_redaction(self):
        anon = self.browser()
        self.assertEqual(anon.get(self.root).status_code, 401)
        other, other_id = self.member("Reader", ["search"])
        self.assertEqual(other.get(self.root).status_code, 403)
        self.assertEqual(other.put(self.route, json=self.payload).status_code, 403)
        self.assertEqual(other.delete(self.route).status_code, 403)
        self.assertEqual(self.client.put(self.route, json=self.payload,
                                         headers={"X-Damiao-User": other_id}).status_code, 401)
        self.assertEqual(self.client.put(self.route, json=self.payload,
                                         headers={"Origin": "https://example.org"}).status_code, 403)
        for value in ("", "dw_" + self.secret, self.secret + "\t", "a b", "中文", self.secret * 129):
            rejected = self.client.put(self.route, json=dict(self.payload, api_key=value))
            self.assertIn(rejected.status_code, (400, 422))
            self.assertNotIn(self.secret, rejected.text)
        bad = self.client.put(self.route, json=dict(self.payload, user_id=other_id))
        self.assertEqual(bad.status_code, 422)
        self.assertNotIn(self.secret, bad.text)
        for name in ("unknown", "ollama"):
            self.assertEqual(self.client.put(self.root + "/" + name, json=self.payload).status_code, 400)
        self.assertFalse(self.master.exists())
        self.assertEqual(self.client.get(self.root).json(), {})

    def test_custom_endpoint_is_pinned_and_removed_provider_can_be_cleared(self):
        custom = self.root + "/custom"
        self.workspace.save(custom_base_url="https://a.example.org/v1",
                            allowed_models=[{"provider": "custom", "model": "demo"}])
        first = self.workspace.providers["custom"]["endpoint_id"]
        payload = dict(self.payload, endpoint_id=first)
        self.client.put(custom, json=payload).raise_for_status()
        self.assertEqual(self.client.get(self.root).json(), {"custom": {"saved": True, "endpoint_id": first}})
        self.workspace.save(custom_base_url="https://b.example.org/v1")
        second = self.workspace.providers["custom"]["endpoint_id"]
        self.assertEqual(load_key(self.accounts, self.user, "custom", second), "")
        self.assertEqual(self.client.put(custom, json=payload).status_code, 409)
        self.assertEqual(self.client.put(self.route, json=self.payload).status_code, 403)
        self.workspace.save(allowed_models=[{"provider": "deepseek", "model": "deepseek-v4-flash"}])
        self.client.delete(custom).raise_for_status()
        self.assertEqual(load_key(self.accounts, self.user, "custom", first), "")

    def test_lost_master_key_or_swapped_ciphertext_fails_closed(self):
        self.client.put(self.route, json=self.payload).raise_for_status()
        master = self.master.read_bytes()
        self.master.unlink()
        self.assertEqual(self.client.put(self.route, json=self.payload).status_code, 503)
        self.assertFalse(self.master.exists())
        with self.assertRaises(HTTPException) as error:
            load_key(self.accounts, self.user, "deepseek", self.provider)
        self.assertEqual(error.exception.detail, "model_key_unavailable")
        self.master.write_bytes(master)
        with self.accounts.connection(write=True) as db:
            db.execute("UPDATE model_keys SET provider = 'openai'")
        with self.assertRaises(HTTPException) as error:
            load_key(self.accounts, self.user, "openai", self.provider)
        self.assertEqual(error.exception.detail, "model_key_unavailable")

    @unittest.skipUnless(os.name == "posix", "Uses POSIX symlinks")
    def test_symlink_is_not_followed(self):
        other = self.data / "unrelated"
        original = os.urandom(32)
        other.write_bytes(original)
        self.master.symlink_to(other)
        self.assertEqual(self.client.put(self.route, json=self.payload).status_code, 503)
        self.assertEqual(other.read_bytes(), original)
        self.assertTrue(self.master.is_symlink())

    def test_chat_uses_account_key_only_on_web(self):
        self.client.put(self.route, json=self.payload).raise_for_status()
        calls = []

        async def fake(client, **params):
            calls.append(params["api_key"])
            yield "ok"

        access = AccessKeys(self.data)
        token = access.create("test", "chat", self.user)["key"]
        for name, value in dict(access=access, usage=Usage(self.accounts), deepseek=Mock(),
                                proxies=Mock(get=lambda provider: None)).items():
            self.enterContext(patch.object(app.state, name, value, create=True))
        body = {"question": "test", "provider": "deepseek", "model": "deepseek-v4-flash",
                "endpoint_id": self.provider}
        with patch("app.main.generate", fake), patch("app.main.retrieve", return_value=[]), patch("app.main.SERVER_KEY", ""):
            response = self.client.post("/api/chat", json=body).raise_for_status()
            self.assertNotIn(self.secret, response.text)
            explicit = uuid4().hex
            self.client.post("/api/chat", json=body,
                             headers={"Authorization": "Bearer " + explicit}).raise_for_status()
            api = self.browser()
            headers = {"Authorization": "Bearer " + token}
            self.assertEqual(api.post("/api/v1/chat", json=body, headers=headers).status_code, 401)
            self.assertEqual(api.get(self.root, headers=headers).status_code, 401)
            self.assertEqual(calls, [self.secret, explicit])
