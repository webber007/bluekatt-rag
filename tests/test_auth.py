"""Exercise the actual middleware, cookies and SQLite account store without Qdrant."""

import os
import sqlite3
import stat
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from uuid import uuid4

from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.access import AccessKeys
from app.usage import Usage
from app.auth import (
    Accounts, CODE_ATTEMPTS, CODE_LIFETIME, LIFETIME, MAX_FAILURES, MAX_REGISTRATIONS, PERMISSIONS,
    VERIFICATION_LIFETIME, WINDOW,
)
from app.main import app


class AdminTests(unittest.TestCase):
    def setUp(self):
        self.data = Path(self.enterContext(TemporaryDirectory()))
        self.accounts = Accounts(self.data)
        self.enterContext(patch.object(app.state, "usage", Usage(self.accounts), create=True))
        self.enterContext(patch.object(app.state, "accounts", self.accounts, create=True))
        self.enterContext(patch.object(app.state, "access", AccessKeys(self.data), create=True))
        self.owner = {"username": "猫管理员", "password": uuid4().hex}
        self.member = {"username": "Team_Admin-2", "password": uuid4().hex}
        self.signup = {**self.member, "email": "reader@example.org"}
        self.verify = {"email": self.signup["email"], "password": self.member["password"]}
        self.mail = Mock()
        self.mail.mode.return_value = "approval"
        self.enterContext(patch.object(app.state, "mail", self.mail, create=True))
        self.client = self.browser()

    def browser(self, host="http://127.0.0.1"):
        client = TestClient(app, base_url=host)
        self.addCleanup(client.close)
        return client

    def setup_owner(self):
        response = self.client.post("/api/auth/setup", json=self.owner).raise_for_status()
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertIn("HttpOnly", response.headers["set-cookie"])
        self.assertIn("SameSite=strict", response.headers["set-cookie"])
        self.assertIn(f"Max-Age={LIFETIME}", response.headers["set-cookie"])
        user = response.json()["user"]
        self.assertEqual(set(user), {"id", "username", "owner", "role", "status", "permissions", "email"})
        self.assertTrue(user["owner"])
        self.assertEqual((user["role"], user["status"], user["permissions"]), ("admin", "active", list(PERMISSIONS)))
        return user

    def test_personal_theme_across_browsers(self):
        self.setup_owner()
        self.client.post("/api/admins", json=dict(self.member, role="user", permissions=[])).raise_for_status()
        member = self.browser()
        path = "/api/auth/theme"
        self.assertEqual(member.put(path, json={"theme": "dark"}).status_code, 401)
        member.post("/api/auth/login", json=self.member).raise_for_status()
        member.put(path, json={"theme": "dark"}).raise_for_status()
        self.assertEqual(member.put(path, json={"theme": "auto"}).status_code, 422)
        other = self.browser()
        other.post("/api/auth/login", json=self.member).raise_for_status()
        self.assertEqual(other.get("/api/auth/session").json()["theme"], "dark")
        self.assertEqual(self.client.get("/api/auth/session").json()["theme"], "light")
        other.put(path, json={"theme": "light"}).raise_for_status()
        self.assertEqual(member.get("/api/auth/session").json()["theme"], "light")

    def test_private_routes_and_independent_api_keys(self):
        ui = {"X-BlueKatt-UI": "1"}
        monitor = self.browser()
        doc = f"/api/documents/{uuid4()}"
        routes = [
            ("GET", "/api/health"), ("POST", "/api/documents"), ("GET", doc + "/download"),
            ("GET", "/api/documents"), ("PUT", doc), ("DELETE", doc), ("POST", "/api/notes"),
            ("POST", "/api/search"), ("POST", "/api/chat"), ("POST", "/api/reindex"),
            ("GET", "/api/libraries"), ("GET", "/api/admins"), ("POST", "/api/admins"),
            ("GET", "/api/access-keys"), ("POST", "/api/auth/password"),
        ]
        self.assertEqual(self.client.get("/api/auth/session").json(),
                         {"initialized": False, "user": None, "registration_mode": "approval"})
        for method, url in routes:
            with self.subTest(method=method, url=url):
                response = self.client.request(method, url, headers=ui)
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.json(), {"detail": "login_required"})
        self.setup_owner()
        key = self.client.post("/api/access-keys", headers=ui, json={"name": "test"}).json()["key"]
        auth = {"Authorization": f"Bearer {key}"}
        self.assertEqual(self.client.get("/api/v1/libraries").status_code, 401)
        self.assertEqual(monitor.get("/api/libraries", headers=auth).status_code, 401)
        self.assertEqual(monitor.post("/api/v1/reindex", headers=auth).status_code, 403)
        self.assertEqual(monitor.get("/api/access-keys", headers=ui).status_code, 401)
        self.assertEqual(self.client.get("/api/access-keys", headers={"X-Dawang-UI": "1"}).status_code, 200)
        self.assertEqual(self.client.get("/api/admins", headers={"X-Damiao-User": "other"}).status_code, 401)

    def test_new_and_legacy_browser_headers(self):
        owner = self.setup_owner()
        for prefix in ("BlueKatt", "Damiao"):
            headers = {f"X-{prefix}-User": owner["id"], f"X-{prefix}-UI": "1"}
            self.client.get("/api/access-keys", headers=headers).raise_for_status()
            headers[f"X-{prefix}-User"] = "other"
            self.assertEqual(self.client.get("/api/access-keys", headers=headers).status_code, 401)
        mixed = {"X-BlueKatt-User": owner["id"], "X-Damiao-User": "other"}
        self.assertEqual(self.client.get("/api/admins", headers=mixed).status_code, 401)

    def test_setup_validation_and_account_database(self):
        url = "/api/auth/setup"
        for name in ("张", "a b", "a\x00b", "a/" * 8, "a" * 33):
            result = self.client.post(url, json={**self.owner, "username": name})
            self.assertEqual(result.json()["detail"], "invalid_username")
        for pwd in ("short", " " * 20, "太" * 129):
            result = self.client.post(url, json={**self.owner, "password": pwd})
            self.assertEqual(result.json()["detail"], "invalid_password")
        self.assertEqual(self.client.post(url, data=self.owner).status_code, 422)
        invalid = self.client.post(url, json={**self.owner, self.owner["password"]: 42})
        self.assertEqual(invalid.json(), {"detail": "invalid_request"})
        for headers in ({"Origin": "http://example.org"}, {"Sec-Fetch-Site": "cross-site"}):
            self.assertEqual(self.client.post(url, json=self.owner, headers=headers).status_code, 403)
        remote = self.browser("http://example.org")
        self.assertEqual(remote.post(url, json=self.owner).json()["detail"], "local_setup_only")
        owner = self.setup_owner()
        self.assertEqual(self.browser().post(url, json=self.member).status_code, 409)
        secret = next(iter(self.client.cookies.values()))
        contents = self.accounts.path.read_bytes()
        for value in (secret, self.owner["password"]):
            self.assertNotIn(value.encode(), contents)
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(self.accounts.path.stat().st_mode), 0o600)
        with patch.object(app.state, "accounts", Accounts(self.data)):
            self.assertEqual(self.client.get("/api/auth/session").json(),
                             {"initialized": True, "user": owner, "theme": "light", "registration_mode": "approval"})
        replay = self.browser()
        replay.cookies.update(self.client.cookies)
        self.assertEqual(self.client.post("/api/auth/logout").status_code, 204)
        self.assertFalse(self.client.cookies)
        self.assertEqual(replay.get("/api/admins").status_code, 401)
        self.assertEqual(self.client.get("/api/auth/session").json(),
                         {"initialized": True, "user": None, "registration_mode": "approval"})

    def test_concurrent_first_setup(self):
        other = self.browser()
        def enroll(client):
            return client.post("/api/auth/setup", json=self.member).status_code
        with ThreadPoolExecutor(2) as workers:
            self.assertCountEqual(workers.map(enroll, [self.client, other]), [200, 409])
        with self.accounts.connection() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM admins").fetchone()[0], 1)

    def test_admin_management_and_revocation(self):
        owner = self.setup_owner()
        added = self.client.post("/api/admins", json=self.member)
        self.assertEqual(added.status_code, 201)
        member = added.json()
        self.assertFalse(member["owner"])
        other = self.browser()
        lower = {**self.member, "username": self.member["username"].lower()}
        self.assertEqual(self.client.post("/api/admins", json=lower).status_code, 409)
        self.assertEqual(other.post("/api/auth/login", json=lower).json()["user"], member)
        self.assertEqual(other.get("/api/admins").json(), [owner, member])
        for user in (member, owner):
            self.assertEqual(other.delete("/api/admins/" + user["id"]).status_code, 403)
        path = "/api/admins/" + member["id"]
        self.assertEqual(self.client.delete(path).status_code, 204)
        self.assertEqual(self.client.delete(path).status_code, 404)
        self.assertEqual(other.get("/api/admins").status_code, 401)
        self.assertEqual(other.post("/api/auth/login", json=lower).json()["detail"], "invalid_credentials")
        self.assertEqual(self.client.get("/api/admins").json(), [owner])

    def test_registration_requires_approval_and_cannot_request_privileges(self):
        visitor = self.browser()
        register = "/api/auth/register"
        self.assertEqual(visitor.post(register, json=self.signup).json()["detail"], "setup_required")
        self.setup_owner()
        self.assertEqual(visitor.post(register, json=self.member).status_code, 422)
        invalid = visitor.post(register, json={**self.signup, "email": "bad\naddress@example.org"})
        self.assertEqual(invalid.json()["detail"], "invalid_email")
        for extra in ({"role": "admin"}, {"owner": True}, {"permissions": ["users"]}, {"status": "active"}):
            self.assertEqual(visitor.post(register, json={**self.signup, **extra}).status_code, 422)
        result = visitor.post(register, json=self.signup)
        self.assertEqual(result.status_code, 201)
        self.assertEqual(result.json(), {"status": "pending"})
        self.assertNotIn("set-cookie", result.headers)
        self.mail.send_code.assert_not_called()
        self.assertEqual(visitor.post(register, json=self.signup).status_code, 409)
        duplicate = {**self.signup, "username": "Second", "email": self.signup["email"].upper()}
        self.assertEqual(visitor.post(register, json=duplicate).json()["detail"], "email_taken")
        self.assertEqual(visitor.post("/api/auth/login", json={**self.member, "password": uuid4().hex})
                         .json()["detail"], "invalid_credentials")
        pending = self.client.get("/api/admins").json()[-1]
        self.assertEqual((pending["status"], pending["role"], pending["permissions"]), ("pending", "user", []))
        self.assertEqual(pending["email"], self.signup["email"])
        path = "/api/admins/" + pending["id"]
        denied = {"role": "user", "permissions": [], "status": "rejected"}
        for code in ("pending_approval", "registration_rejected"):
            blocked = visitor.post("/api/auth/login", json=self.member)
            self.assertEqual(blocked.status_code, 403)
            self.assertEqual(blocked.json()["detail"], code)
            self.assertIsNone(visitor.get("/api/auth/session").json()["user"])
            self.assertEqual(visitor.patch(path, json=denied).status_code, 401)
            if code == "pending_approval":
                self.assertEqual(self.client.patch(path, json=denied).json()["status"], "rejected")
        allow = {"role": "user", "permissions": ["search"], "status": "active"}
        approved = self.client.patch(path, json=allow).raise_for_status().json()
        self.assertEqual(approved, {**pending, **allow})
        self.assertEqual(visitor.post("/api/auth/login", json=self.member).json()["user"], approved)
        self.assertEqual(visitor.get("/api/admins").status_code, 403)
        self.assertEqual(visitor.patch(path, json={**allow, "role": "admin"}).status_code, 403)
        self.assertEqual(visitor.delete(path).status_code, 403)
        self.assertEqual(visitor.post("/api/admins", json=self.member).status_code, 403)
        self.assertEqual(visitor.get("/api/access-keys", headers={"X-Damiao-UI": "1"}).status_code, 403)
        change = {"current_password": self.member["password"], "password": uuid4().hex}
        self.assertEqual(visitor.post("/api/auth/password", json=change).json()["user"], approved)
        updated = {**allow, "permissions": ["chat", "upload"]}
        self.client.patch(path, json=updated).raise_for_status()
        self.assertIsNone(visitor.get("/api/auth/session").json()["user"])
        login = visitor.post("/api/auth/login", json={**self.member, "password": change["password"]})
        self.assertEqual(login.json()["user"], {**approved, **updated})
        self.assertEqual(visitor.post("/api/auth/logout").status_code, 204)

    def test_managers_cannot_delegate_or_change_permissions_they_do_not_have(self):
        owner = self.setup_owner()
        path = "/api/admins"
        limited = {**self.member, "role": "admin", "permissions": ["search", "users"]}
        manager = self.client.post(path, json=limited).raise_for_status().json()
        reviewer = self.browser()
        reviewer.post("/api/auth/login", json=self.member).raise_for_status()
        new = {"username": "visitor", "password": uuid4().hex}
        for body, expected in (
            ({**new, "role": "user", "permissions": ["api"]}, 400),
            ({**new, "role": "admin", "permissions": ["unknown"]}, 400),
            ({**new, "role": "admin", "permissions": ["api"]}, 403),
            (new, 403),
        ):
            self.assertEqual(reviewer.post(path, json=body).status_code, expected)
        account = reviewer.post(path, json={**new, "role": "user", "permissions": ["search"]}).json()
        self.assertEqual(account["status"], "active")
        target = path + "/" + account["id"]
        update = {"role": "admin", "permissions": ["api"], "status": "active"}
        self.assertEqual(reviewer.patch(target, json=update).status_code, 403)
        self.client.patch(target, json=update).raise_for_status()
        for user in (owner, manager, account):
            url = path + "/" + user["id"]
            self.assertEqual(reviewer.patch(url, json={**update, "permissions": []}).status_code, 403)
            self.assertEqual(reviewer.delete(url).status_code, 403)
        self.assertEqual(self.client.patch(target, json={**update, "role": "user"}).status_code, 400)
        other = self.browser()
        other.post("/api/auth/login", json=new).raise_for_status()
        self.assertEqual(other.get(path).status_code, 403)
        self.assertEqual(other.post(path, json=self.member).status_code, 403)
        self.assertEqual(other.patch(target, json=update).status_code, 403)
        self.assertEqual(other.delete(target).status_code, 403)

    def test_registration_throttle_is_independent_of_login(self):
        self.setup_owner()
        visitor = self.browser()
        now = int(time.time())
        with patch("app.auth.time.time", return_value=now):
            for _ in range(MAX_REGISTRATIONS):
                invalid = visitor.post("/api/auth/register", json={**self.signup, "password": "short"})
                self.assertEqual(invalid.status_code, 400)
            blocked = visitor.post("/api/auth/register", json=self.signup)
            self.assertEqual(blocked.status_code, 429)
            self.assertEqual(blocked.headers["retry-after"], str(WINDOW))
            self.assertEqual(self.browser().post("/api/auth/login", json=self.owner).status_code, 200)
        with patch("app.auth.time.time", return_value=now + WINDOW):
            self.assertEqual(visitor.post("/api/auth/register", json=self.signup).status_code, 201)

    def begin_email_registration(self):
        self.mail.mode.return_value = "email"
        visitor = self.browser()
        self.assertEqual(visitor.get("/api/auth/session").json()["registration_mode"], "email")
        response = visitor.post("/api/auth/register", json=self.signup)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json(), {"status": "unverified"})
        self.assertNotIn("set-cookie", response.headers)
        address, code = self.mail.send_code.call_args.args
        self.assertEqual(address, self.signup["email"])
        self.assertRegex(code, "^[0-9]{6}$")
        self.assertNotIn(code, response.text)
        return visitor, {**self.verify, "code": code}

    def test_email_registration_needs_password_and_one_time_code(self):
        owner = self.setup_owner()
        visitor, payload = self.begin_email_registration()
        self.assertEqual(self.client.get("/api/admins").json(), [owner])
        self.assertEqual(visitor.post("/api/auth/login", json=self.member).json()["detail"], "unverified_email")
        self.assertEqual(visitor.post("/api/auth/register", json=self.signup).json()["detail"], "email_taken")
        with self.accounts.connection() as db:
            row = db.execute("SELECT * FROM verifications").fetchone()
            self.assertNotIn(payload["password"].encode(), row["password"])
            self.assertNotEqual(payload["code"].encode(), row["code_digest"])
        for action, body in (("verify", payload), ("resend", self.verify)):
            result = visitor.post("/api/auth/" + action, json={**body, "password": uuid4().hex})
            self.assertEqual(result.json()["detail"], "invalid_credentials")
        self.assertEqual(visitor.post("/api/auth/verify", json={**payload, "role": "admin"}).status_code, 422)
        other = self.browser()
        with ThreadPoolExecutor(2) as workers:
            results = list(workers.map(lambda c: c.post("/api/auth/verify", json=payload), (visitor, other)))
        self.assertCountEqual([r.status_code for r in results], [200, 400])
        self.assertEqual([r.json() for r in results if r.is_success], [{"status": "active"}])
        self.assertTrue(all("set-cookie" not in r.headers for r in results))
        self.assertIsNone(visitor.get("/api/auth/session").json()["user"])
        user = visitor.post("/api/auth/login", json=self.member).raise_for_status().json()["user"]
        self.assertEqual((user["role"], user["status"], user["permissions"]), ("user", "active", ["chat", "search", "personal_api"]))
        self.assertEqual(user["email"], payload["email"])
        self.assertFalse(user["owner"])
        self.assertEqual(visitor.get("/api/admins").status_code, 403)
        self.assertEqual(self.client.get("/api/admins").json(), [owner, user])

    def test_code_limits_renewal_and_expiry(self):
        self.setup_owner()
        now = int(time.time())
        with patch("app.auth.time.time", return_value=now), patch("app.auth.secrets.randbelow", return_value=1234):
            visitor, payload = self.begin_email_registration()
            self.assertEqual(payload["code"], "001234")
            blocked = visitor.post("/api/auth/resend", json=self.verify)
            self.assertEqual(blocked.status_code, 429)
            self.assertEqual(blocked.headers["retry-after"], str(WINDOW))
            for _ in range(CODE_ATTEMPTS):
                bad = visitor.post("/api/auth/verify", json={**payload, "code": "999999"})
                self.assertEqual(bad.json()["detail"], "invalid_code")
            self.assertEqual(visitor.post("/api/auth/verify", json=payload).status_code, 429)
        with patch("app.auth.time.time", return_value=now + WINDOW), patch("app.auth.secrets.randbelow", return_value=2222):
            self.assertEqual(visitor.post("/api/auth/resend", json=self.verify).json(), {"status": "unverified"})
            self.assertEqual(visitor.post("/api/auth/verify", json=payload).json()["detail"], "invalid_code")
            payload["code"] = self.mail.send_code.call_args.args[1]
        with patch("app.auth.time.time", return_value=now + WINDOW + CODE_LIFETIME):
            self.assertEqual(visitor.post("/api/auth/verify", json=payload).json()["detail"], "code_expired")
        with patch("app.auth.time.time", return_value=now + WINDOW + VERIFICATION_LIFETIME):
            self.assertEqual(visitor.post("/api/auth/resend", json=self.verify).json()["detail"], "invalid_credentials")
            self.assertEqual(visitor.post("/api/auth/register", json=self.signup).status_code, 201)

    def test_mode_switch_never_approves_previous_registrations(self):
        self.setup_owner()
        signup = {**self.signup, "email": "pending@example.org", "username": "pending"}
        self.browser().post("/api/auth/register", json=signup).raise_for_status()
        visitor, payload = self.begin_email_registration()
        self.assertEqual(visitor.post("/api/auth/register", json=signup).status_code, 409)
        previous = {k: signup[k] for k in ("username", "password")}
        self.assertEqual(visitor.post("/api/auth/login", json=previous).json()["detail"], "pending_approval")
        self.mail.mode.return_value = "approval"
        for action, body in (("verify", payload), ("resend", self.verify)):
            result = visitor.post("/api/auth/" + action, json=body)
            self.assertEqual(result.json()["detail"], "registration_mode_changed")
        self.accounts.clear_verifications()
        self.mail.mode.return_value = "email"
        self.assertEqual(visitor.post("/api/auth/verify", json=payload).status_code, 400)
        self.assertEqual([p["status"] for p in self.client.get("/api/admins").json()], ["active", "pending"])

    def test_delivery_failure_allows_retry_and_releases_write_lock(self):
        self.setup_owner()
        self.mail.mode.return_value = "email"
        visitor = self.browser()

        def failure(email, code):
            with self.accounts.connection(write=True) as db:
                self.assertIsNone(db.execute("SELECT code_digest FROM verifications WHERE email = ?", (email,)).fetchone()[0])
            raise HTTPException(502, "email_send_failed")

        self.mail.send_code.side_effect = failure
        result = visitor.post("/api/auth/register", json=self.signup)
        self.assertEqual(result.status_code, 502)
        self.assertEqual(result.json()["detail"], "email_send_failed")
        self.mail.send_code.side_effect = None
        self.begin_email_registration()

    def test_existing_admins_and_sessions_survive_migration(self):
        owner = self.setup_owner()
        member = self.client.post("/api/admins", json=self.member).json()
        # Rebuild the original six-column table using the generated credentials.
        with closing(sqlite3.connect(self.accounts.path)) as db:
            db.executescript("""
                CREATE TABLE legacy (
                    id TEXT PRIMARY KEY, username TEXT NOT NULL, canonical TEXT NOT NULL UNIQUE,
                    owner INTEGER NOT NULL, salt BLOB NOT NULL, password BLOB NOT NULL
                );
                INSERT INTO legacy SELECT id, username, canonical, owner, salt, password FROM admins;
                DROP TABLE admins;
                ALTER TABLE legacy RENAME TO admins;
            """)
        with patch.object(app.state, "accounts", Accounts(self.data)):
            self.assertEqual(self.client.get("/api/admins").json(), [owner, member])
            visitor = self.browser()
            self.assertEqual(visitor.post("/api/auth/login", json=self.member).json()["user"], member)
            self.browser().post("/api/auth/register", json={**self.signup, "username": "reader"}).raise_for_status()
        with patch.object(app.state, "accounts", Accounts(self.data)):
            last = self.client.get("/api/admins").json()[-1]
            self.assertEqual((last["role"], last["status"], last["permissions"]), ("user", "pending", []))

    def test_change_password_rotates_and_revokes_other_sessions(self):
        self.setup_owner()
        other = self.browser()
        other.post("/api/auth/login", json=self.owner).raise_for_status()
        old = self.browser()
        old.cookies.update(self.client.cookies)
        new_password = uuid4().hex
        body = {"current_password": "incorrect!", "password": new_password}
        self.assertEqual(self.client.post("/api/auth/password", json=body).json()["detail"], "incorrect_password")
        body["current_password"] = self.owner["password"]
        self.client.post("/api/auth/password", json=body).raise_for_status()
        self.assertEqual(old.get("/api/admins").status_code, 401)
        self.assertEqual(other.get("/api/admins").status_code, 401)
        self.assertEqual(self.client.get("/api/admins").status_code, 200)
        self.assertEqual(other.post("/api/auth/login", json=self.owner).status_code, 400)
        self.owner["password"] = new_password
        self.assertEqual(other.post("/api/auth/login", json=self.owner).status_code, 200)

    def test_expiry_and_throttling(self):
        self.setup_owner()
        other = self.browser("https://localhost")
        url = "/api/auth/login"
        with self.accounts.connection(write=True) as db:
            db.execute("UPDATE sessions SET expires = 0")
        self.assertEqual(self.client.get("/api/admins").status_code, 401)
        now = int(time.time())
        with patch("app.auth.time.time", return_value=now):
            for _ in range(MAX_FAILURES):
                result = other.post(url, json={**self.owner, "password": "wrong"})
                self.assertEqual(result.json()["detail"], "invalid_credentials")
            blocked = other.post(url, json=self.owner)
            self.assertEqual(blocked.status_code, 429)
            self.assertEqual(blocked.headers["retry-after"], str(WINDOW))
        with patch("app.auth.time.time", return_value=now + WINDOW):
            response = other.post(url, json=self.owner).raise_for_status()
            self.assertIn("Secure", response.headers["set-cookie"])
