import json
import os
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urljoin

from fastapi.testclient import TestClient

from app.main import app, asset_version


class StaticFileTests(unittest.TestCase):
    def test_account_menu_in_sidebar_contains_role_settings_and_sign_out(self):
        client = TestClient(app)
        self.addCleanup(client.close)
        page = client.get("/").raise_for_status().text
        sidebar = page.split('<aside id="sidebar">', 1)[1].split('</aside>', 1)[0]
        trigger, popup = sidebar.split('<div id="account-popup" hidden>', 1)
        self.assertIn('id="identity" aria-haspopup="menu" aria-expanded="false" aria-controls="account-menu"', trigger)
        self.assertIn('id="who"', trigger)
        self.assertIn('id="account-role"', popup)
        self.assertIn('id="account-menu" role="menu"', popup)
        self.assertEqual(popup.count('role="menuitem"'), 2)
        for control in ("settings", "menu-logout"):
            self.assertIn(f'id="{control}"', popup)
            self.assertEqual(page.count(f'id="{control}"'), 1)

    def test_document_management_is_only_in_library_settings(self):
        client = TestClient(app)
        self.addCleanup(client.close)
        page = client.get("/").raise_for_status().text
        chat = page.split('<aside id="sidebar">', 1)[1].split("</main>", 1)[0]
        settings = page.split('<dialog id="preferences"', 1)[1].split("</dialog>", 1)[0]
        libraries = settings.split('<section id="libraries"', 1)[1].split("</section>", 1)[0]
        for control in ("library-name", "count", "files", "upload", "doc-filter", "documents"):
            self.assertNotIn(f'id="{control}"', chat)
            self.assertIn(f'id="{control}"', libraries)
            self.assertEqual(page.count(f'id="{control}"'), 1)
        self.assertNotIn('type="file"', chat)
        self.assertNotIn('id="attach"', chat)
        self.assertRegex(chat, r'<div class="scope-control" data-allow="search" hidden>\s*<button [^>]*id="scope"')
        self.assertRegex(chat, r'<button [^>]*id="save-note" data-allow="upload" [^>]*hidden>')
        allowed = re.search(r'data-page="libraries" data-allow="([^"]+)"', settings).group(1)
        self.assertEqual(set(allowed.split()), {"libraries", "create_library", "upload", "search", "edit", "delete"})

    def test_footer_links_to_project_and_loads_icon_locally(self):
        client = TestClient(app)
        self.addCleanup(client.close)
        page = client.get("/").raise_for_status().text
        link = re.search(r'<a id="bluekatt-credit".*?</a>', page, flags=re.S).group()
        self.assertIn('href="https://github.com/webber007/bluekatt-rag"', link)
        self.assertIn('target="_blank"', link)
        self.assertIn('rel="noopener noreferrer"', link)
        self.assertIn("基于 BlueKatt-Rag 搭建", link)
        icon = re.search(r'src="(/assets/[0-9a-f]+/github.svg)"', link).group(1)
        self.assertIn("image/svg+xml", client.get(icon).raise_for_status().headers["content-type"])

    def test_page_uses_versioned_modules(self):
        # No lifespan needed for the static routes.
        client = TestClient(app)
        self.addCleanup(client.close)
        page = client.get("/")
        self.assertEqual(page.headers["cache-control"], "no-store")
        self.assertIn(".md", page.text)
        entry = re.search(r'<script src="([^"]+)"', page.text).group(1)
        self.assertRegex(entry, r"^/assets/[0-9a-f]+/start\.js$")
        bootstrap = client.get(entry).raise_for_status()
        self.assertIn('class="locked"', page.text)
        self.assertIn("大蓝猫知识库", page.text)
        self.assertNotIn("大旺知识库", page.text)
        self.assertNotIn("大喵知识库", page.text)
        self.assertIn("BLUEKATT_API_KEY", page.text)
        self.assertIn('await import("./app.js")', bootstrap.text)
        for resource in ("session.js", "account.js", "account.css", "messages.js",
                         "server-errors.js", "i18n.js", "reader.svg"):
            client.get(urljoin(entry, resource)).raise_for_status()
        script = client.get(urljoin(entry, "./app.js")).raise_for_status()
        self.assertIn("markdown", script.text)
        self.assertIn("./models.js", script.text)
        models = client.get(urljoin(entry, "./models.js")).raise_for_status()
        self.assertIn("./key-store.js", models.text)
        client.get(urljoin(entry, "./models.css")).raise_for_status()
        client.get(urljoin(entry, "./key-store.js")).raise_for_status()
        self.assertEqual(client.get("/static/app.js").headers["cache-control"], "no-store")

    def test_english_schema_matches_public_api_and_does_not_change_chinese(self):
        client = TestClient(app)
        self.addCleanup(client.close)
        original = client.get("/openapi.json").raise_for_status().json()
        english = client.get("/openapi.en.json").raise_for_status().json()
        self.assertEqual("BlueKatt-Rag API", english["info"]["title"])
        self.assertNotRegex(json.dumps(english, ensure_ascii=False), r"[一-龥]")
        self.assertEqual(client.get("/openapi.json").json(), original)
        self.assertEqual("大蓝猫知识库 · BlueKatt-Rag API", original["info"]["title"])
        for schema in (original, english):
            self.assertEqual(schema["info"]["license"]["identifier"], "Apache-2.0")
            self.assertTrue(all(path.startswith("/api/v1/") for path in schema["paths"]))
            self.assertEqual(sum(map(len, schema["paths"].values())), 15)
        self.assertEqual(english["paths"].keys(), original["paths"].keys())
        self.assertIn("/openapi.en.json", client.get("/docs/en").raise_for_status().text)

    def test_same_size_and_timestamp_still_get_new_url(self):
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            module = directory / "key-store.js"
            module.write_bytes(b"old")
            os.utime(module, (100, 100))
            old = asset_version(directory)
            module.write_bytes(b"new")
            os.utime(module, (100, 100))
            self.assertNotEqual(asset_version(directory), old)
