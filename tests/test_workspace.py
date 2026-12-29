"""First-run setup and published-library boundaries, without model downloads."""

import base64
import io
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from uuid import uuid4

from fastapi.testclient import TestClient
from PIL import Image

from app.access import AccessKeys
from app.auth import Accounts
from app.catalog import Catalog
from app.main import app
from app.reverse_proxy import ReverseProxy
from app.usage import Usage
from app.workspace import Workspace


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        accounts = Accounts(root)
        catalog = Catalog(root, Mock())
        self.workspace = Workspace(catalog, "deepseek-v4-flash")
        for name, value in dict(accounts=accounts, access=AccessKeys(root), usage=Usage(accounts),
                                workspace=self.workspace, catalog=catalog, mail=Mock(mode=lambda: "approval")).items():
            self.enterContext(patch.object(app.state, name, value, create=True))
        self.owner = {"username": "Owner", "password": uuid4().hex}
        self.client = self.browser()
        self.setup = "/api/auth/setup"

    def browser(self):
        client = TestClient(app, base_url="http://127.0.0.1")
        self.addCleanup(client.close)
        return client

    def test_setup_persists_brand_and_only_selected_model(self):
        buf = io.BytesIO()
        Image.new("RGB", (40, 20), "blue").save(buf, "JPEG")
        picture = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
        model = {"provider": "custom", "model": "test-1"}
        config = {"title": " Read room ", "avatar": picture, "language": "en",
                  "model": dict(model, custom_base_url="https://models.example.org/v1/chat/completions")}
        other = self.browser()
        self.assertIn("custom", other.get("/api/setup/providers").json()["providers"])
        result = self.client.post(self.setup, json=dict(self.owner, workspace=config)).raise_for_status().json()
        self.assertTrue(result["user"]["owner"])
        stored = Workspace(self.workspace.catalog, self.workspace.default_model)
        self.assertEqual(stored.models, [model])
        self.assertEqual(stored.data["custom_base_url"], "https://models.example.org/v1")
        self.assertEqual(result["setup_model"], dict(model, endpoint_id=stored.providers["custom"]["endpoint_id"]))
        self.assertNotIn(self.owner["password"], stored.path.read_text())
        public = other.get("/api/branding").json()
        self.assertEqual(public, stored.data["branding"])
        self.assertIs(public["show_attribution"], True)
        self.assertEqual((public["title"], public["language"]), ("Read room", "en"))
        self.assertTrue(public["avatar"].startswith("data:image/png;base64,"))
        with Image.open(io.BytesIO(base64.b64decode(public["avatar"].split(",")[1]))) as image:
            self.assertEqual(image.size, (192, 192))
        self.assertEqual(other.get("/api/setup/providers").status_code, 409)
        self.assertEqual(other.post(self.setup, json=dict(self.owner, workspace={})).status_code, 409)
        self.assertEqual(other.get("/api/branding").json(), public)
        self.assertEqual(self.client.post("/api/chat", json={"question": "x"}).status_code, 403)

    def test_attribution_defaults_to_visible_and_survives_legacy_updates(self):
        public = self.browser()
        self.assertIs(public.get("/api/branding").json()["show_attribution"], True)
        self.client.post(self.setup, json=self.owner).raise_for_status()
        original = {"title": "Room", "avatar": "", "language": "en"}
        self.workspace.save(branding=original)
        visible = dict(original, show_attribution=True)
        self.assertEqual(public.get("/api/branding").json(), visible)
        path = "/api/settings/branding"
        hidden = dict(original, show_attribution=False)
        self.assertEqual(public.put(path, json=hidden).status_code, 401)
        self.assertEqual(self.client.put(path, json=hidden).raise_for_status().json(), hidden)
        self.assertEqual(public.get("/api/branding").json(), hidden)
        restarted = Workspace(self.workspace.catalog, self.workspace.default_model)
        with patch.object(app.state, "workspace", restarted):
            self.assertEqual(public.get("/api/branding").json(), hidden)
            self.assertEqual(self.client.put(path, json=original).raise_for_status().json(), hidden)
            self.assertEqual(self.client.put(path, json=dict(original, show_attribution="false")).status_code, 422)
            self.client.put(path, json=visible).raise_for_status()
            self.assertEqual(public.get("/api/branding").json(), visible)

    def test_invalid_workspace_rolls_back_first_owner_and_session(self):
        for bad in ({"title": "Book\nroom"}, {"avatar": "data:image/png;base64,YWJj"},
                    {"model": {"provider": "custom", "model": "xyz", "custom_base_url": "ftp://example.org"}},
                    {"model": {"provider": "deepseek", "model": "xyz", "api_key": uuid4().hex}}):
            response = self.client.post(self.setup, json=dict(self.owner, workspace=bad))
            self.assertIn(response.status_code, (400, 422))
            self.assertFalse(self.client.get("/api/auth/session").json()["initialized"])
            self.assertFalse(self.client.cookies)
            self.assertFalse(self.workspace.path.exists())
        defaults = self.workspace.models
        response = self.client.post(self.setup, json=dict(self.owner, workspace={"language": "en", "model": None}))
        self.assertIsNone(response.raise_for_status().json()["setup_model"])
        self.assertEqual(self.workspace.models, defaults)
        response = self.client.put("/api/settings/branding", json={"title": "New", "avatar": ""})
        self.assertEqual(response.json()["language"], "en")

    def test_remote_setup_needs_both_nginx_and_separate_single_use_code(self):
        marker, code = uuid4().hex, uuid4().hex + uuid4().hex
        domain = "read.example.org"
        # Build the inner local app's middleware before configuring the test proxy.
        self.client.get("/api/auth/session").raise_for_status()
        with patch.dict(os.environ, BLUEKATT_DOMAIN=domain, BLUEKATT_PROXY_TOKEN=marker, BLUEKATT_SETUP_TOKEN=code,
                        BLUKATT_DOMAIN="old.example.org", BLUKATT_PROXY_TOKEN=uuid4().hex, BLUKATT_SETUP_TOKEN=uuid4().hex):
            remote = TestClient(ReverseProxy(app), base_url="https://" + domain)
            self.addCleanup(remote.close)
            payload = dict(self.owner, workspace={"title": "远程书房"}, setup_token=code)
            self.assertEqual(remote.post(self.setup, json=payload).status_code, 403)
            proxy = ("X-BlueKatt-Proxy", marker)
            client = ("X-BlueKatt-Client", "192.0.2.1")
            legacy = ("X-BluKatt-Client", "192.0.2.2")
            for headers in ([proxy, legacy], [proxy, client, legacy], [proxy, client, client],
                            [("X-BlueKatt-Proxy", os.environ["BLUKATT_PROXY_TOKEN"]), client]):
                self.assertEqual(remote.post(self.setup, headers=headers, json=payload).status_code, 403)
            remote.headers.update([proxy, client])
            for wrong in ("", marker):
                self.assertEqual(remote.post(self.setup, json=dict(payload, setup_token=wrong)).status_code, 403)
            result = remote.post(self.setup, json=payload).raise_for_status()
            self.assertIn("Secure", result.headers["set-cookie"])
            ui = {"X-BlueKatt-UI": "1", "X-BlueKatt-User": result.json()["user"]["id"]}
            remote.get("/api/access-keys", headers=ui).raise_for_status()
            ui["X-BlueKatt-User"] = "other"
            self.assertEqual(remote.get("/api/access-keys", headers=ui).status_code, 401)
            self.assertEqual(remote.post(self.setup, json=payload).status_code, 409)

    def test_legacy_nginx_still_allows_verified_owner_setup(self):
        marker, code = uuid4().hex, uuid4().hex + uuid4().hex
        domain = "old.example.org"
        self.client.get("/api/auth/session").raise_for_status()
        with patch.dict(os.environ, BLUKATT_DOMAIN=domain, BLUKATT_PROXY_TOKEN=marker, BLUKATT_SETUP_TOKEN=code):
            remote = TestClient(ReverseProxy(app), base_url="https://" + domain)
            self.addCleanup(remote.close)
            headers = {"X-BluKatt-Proxy": marker, "X-BluKatt-Client": "192.0.2.1"}
            result = remote.post(self.setup, headers=headers, json=dict(self.owner, setup_token=code))
            self.assertIn("Secure", result.raise_for_status().headers["set-cookie"])

    def test_library_grants_multi_search_and_creator(self):
        self.client.post(self.setup, json=self.owner).raise_for_status()
        other, hidden = [self.client.post("/api/libraries", json={"name": name}).json()["id"]
                         for name in ("Shared", "Private")]
        credentials = {"username": "Author", "password": uuid4().hex}
        data = {**credentials, "role": "user", "permissions": ["create_library", "chat"],
                "library_grants": {"default": ["search"], other: ["search", "upload"]}}
        person = self.client.post("/api/admins", json=data).raise_for_status().json()
        member = self.browser()
        member.post("/api/auth/login", json=credentials).raise_for_status()
        self.assertEqual({lib["id"] for lib in member.get("/api/libraries").json()}, {"default", other})
        self.assertEqual(member.get("/api/documents?library_id=" + hidden).status_code, 403)
        self.assertEqual(member.post("/api/notes", json={"text": "denied"}).status_code, 403)
        first = self.client.post("/api/notes", json={"text": "first"}).raise_for_status().json()
        second = member.post("/api/notes", json={"text": "second", "library_id": other}).raise_for_status().json()
        query = {"question": "both", "library_ids": ["default", other]}
        index = self.workspace.catalog.index
        index.search.return_value = []
        member.post("/api/search", json=query).raise_for_status()
        index.search.assert_called_once_with("both", [first["id"], second["id"]])
        index.search.reset_mock()
        self.client.post("/api/search", json={"question": "admin"}).raise_for_status()
        index.search.assert_called_once_with("admin", [first["id"], second["id"]])
        self.assertEqual(self.client.post("/api/search", json={
            "question": "restricted", "document_ids": [second["id"]]}).status_code, 404)
        query["library_ids"].append(hidden)
        self.assertEqual(member.post("/api/search", json=query).status_code, 403)
        own = member.post("/api/libraries", json={"name": "Mine"}).raise_for_status().json()["id"]
        doc = member.post("/api/notes", json={"text": "start", "library_id": own}).raise_for_status().json()
        path = "/api/documents/" + doc["id"]
        edit = {key: doc[key] for key in ("filename", "revision", "library_id")}
        edit["text"] = "start\n\nend"
        member.put(path, json=edit).raise_for_status()
        self.assertEqual(member.get(path).json()["text"], edit["text"])
        self.assertEqual(member.put(path, json=edit).status_code, 409)
        self.assertEqual(member.delete("/api/documents/" + second["id"]).status_code, 403)
        member.delete(path).raise_for_status()
        update = {"role": "user", "status": "active", "permissions": [], "library_grants": {other: ["search"]}}
        self.client.patch("/api/admins/" + person["id"], json=update).raise_for_status()
        member.post("/api/auth/login", json=credentials).raise_for_status()
        self.assertEqual(member.get("/api/documents?library_id=" + own).status_code, 403)

    def test_personal_keys_follow_library_and_user_permissions(self):
        self.client.post(self.setup, json=self.owner).raise_for_status()
        published = self.client.post("/api/libraries", json={"name": "Public"}).json()["id"]
        self.client.put("/api/settings/library", json={"library_id": published}).raise_for_status()
        account = {"username": "Reader", "password": uuid4().hex}
        grants = {"role": "user", "permissions": ["search", "personal_api"]}
        user = self.client.post("/api/admins", json={**account, **grants}).raise_for_status().json()
        member = self.browser()
        member.post("/api/auth/login", json=account).raise_for_status()
        change = {"title": "x", "avatar": "", "show_attribution": False}
        self.assertEqual(member.put("/api/settings/branding", json=change).status_code, 403)
        self.assertIs(member.get("/api/branding").json()["show_attribution"], True)
        self.assertEqual(member.get("/api/documents?library_id=default").status_code, 403)
        headers = {"X-Damiao-UI": "1"}
        path = "/api/access-keys"
        shared = self.client.post(path, headers=headers, json={"name": "Shared"}).json()
        self.assertEqual(member.get(path, headers=headers).json(), [])
        self.assertEqual(member.delete(path + "/" + shared["id"], headers=headers).status_code, 404)
        self.assertEqual(member.post(path, headers=headers, json={"name": "Write", "scope": "write"}).status_code, 403)
        key = member.post(path, headers=headers, json={"name": "My key"}).json()
        api = self.browser()
        api.headers.update({"Authorization": "Bearer " + key["key"]})
        self.assertEqual([item["id"] for item in api.get("/api/v1/libraries").json()], [published])
        self.assertEqual(api.get("/api/v1/documents").status_code, 200)
        self.assertEqual(api.get("/api/v1/documents?library_id=default").status_code, 403)
        self.client.put("/api/settings/library", json={"library_id": "default"}).raise_for_status()
        self.assertEqual(api.get("/api/v1/documents?library_id=" + published).status_code, 403)
        self.assertEqual(api.get("/api/v1/documents?library_id=default").status_code, 200)
        self.client.patch("/api/admins/" + user["id"], json={
            "role": "user", "permissions": ["search"], "status": "active"}).raise_for_status()
        self.assertEqual(api.get("/api/v1/libraries").status_code, 401)
