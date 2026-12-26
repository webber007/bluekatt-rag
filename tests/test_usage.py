"""Usage accounting and HTTP permission tests with isolated account databases."""

import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import auth, usage


MODEL = {"provider": "deepseek", "model": "deepseek-v4-flash"}
MODELS = [MODEL, {"provider": "custom", "model": "test-model"}]


class UsageTests(unittest.TestCase):
    def setUp(self):
        self.data = Path(self.enterContext(TemporaryDirectory()))
        self.accounts = auth.Accounts(self.data)
        # Simulate a pre-upgrade owner and members enrolled after migration.
        self.owner = self.enroll("Owner", owner=True)
        self.store = usage.Usage(self.accounts)
        self.reader = self.enroll("Reader")
        self.key = {"id": str(uuid4()), "name": "Reader API", "prefix": "dw_abcdefgh",
                    "key": "dw_" + "x" * 43, "digest": b"private"}

    def enroll(self, name, owner=False, status="active"):
        account = auth.Credentials(username=name, password=uuid4().hex)
        with self.accounts.connection(write=True) as db, patch("app.auth.password_digest", return_value=b"test"):
            return self.accounts.enroll(db, account, owner=owner, role="admin" if owner else "user", status=status)["id"]

    def configure(self, **changes):
        self.store.configure(usage.Settings(**changes), MODELS)

    def begin(self, user=None, prompt=20, channel="web", key=None, model=MODEL):
        return self.store.begin(user or self.owner, channel, key, model["provider"], model["model"], prompt)

    def test_default_off_migration_and_enrollment(self):
        defaults = self.store.admin(MODELS)["defaults"]
        self.assertEqual(defaults, {"statistics": False, "limited": False, "balance": 100000})
        for member in self.owner, self.reader:
            ticket = self.begin(member)
            self.assertFalse(ticket.tracking)
            self.assertIsNone(ticket.max_tokens)
            self.store.finish(ticket, 30, 80, True, True)
            self.store.record_call(member, "mcp", self.key, "search", True)
            report = self.store.report(member)
            self.assertEqual((report["balance"], report["reserved"], report["total_logs"]), (100000, 0, 0))
        new = {"statistics": True, "limited": True, "balance": 200}
        self.configure(defaults=new)
        member = self.enroll("New member".replace(" ", "_"))
        self.enroll("Awaiting_review", status="pending")
        restarted = usage.Usage(auth.Accounts(self.data))
        config = restarted.admin(MODELS)
        self.assertEqual(config["defaults"], new)
        self.assertEqual([u["id"] for u in config["users"]], [self.owner, self.reader, member])
        self.assertEqual(restarted.report(member)["balance"], 200)
        self.assertEqual(restarted.report(self.owner)["balance"], 100000)
        self.assertFalse(restarted.report(self.reader)["limited"])
        self.configure(defaults=new, apply_existing=True)
        self.assertTrue(restarted.report(self.owner)["statistics"])
        self.assertTrue(restarted.report(self.reader)["limited"])
        self.assertEqual(restarted.report(self.reader)["balance"], 100000)

    def test_model_limits_are_independent_and_exact(self):
        self.configure(models=[{**MODEL, "max_tokens": 12345}])
        ticket = self.begin()
        self.assertFalse(ticket.tracking)
        self.assertEqual((ticket.max_tokens, ticket.model_limit), (12345, 12345))
        self.assertIsNone(self.begin(model=MODELS[1]).max_tokens)
        self.configure(users=[{"id": self.owner, "limited": True, "balance": 100}])
        ticket = self.begin()
        self.assertTrue(ticket.tracking)
        self.assertEqual((ticket.max_tokens, ticket.model_limit), (80, 12345))
        self.store.finish(ticket, 20, 25, True, True)
        self.assertEqual(self.store.report(self.owner)["balance"], 55)
        self.assertFalse(self.store.report(self.owner)["logs"])
        self.configure(models=[{**MODEL, "max_tokens": None}])
        self.assertIsNone(self.store.admin(MODELS)["models"][0]["max_tokens"])
        with self.assertRaises(HTTPException):
            self.configure(models=[{**MODEL, "provider": "unknown", "max_tokens": 50}])
        with self.assertRaises(ValidationError):
            self.configure(models=[{**MODEL, "max_tokens": 0}])

    def test_reservations_block_overspend_and_settle_interrupted_streams_once(self):
        self.configure(users=[{"id": self.owner, "limited": True, "balance": 100, "statistics": True}],
                       models=[{**MODEL, "max_tokens": 30}])

        def start(_):
            try:
                return self.begin()
            except HTTPException as exc:
                self.assertEqual((exc.status_code, exc.detail), (429, "quota_exhausted"))

        with ThreadPoolExecutor(max_workers=6) as pool:
            tickets = [t for t in pool.map(start, range(6)) if t]
        self.assertEqual(len(tickets), 2)
        self.assertEqual(self.store.report(self.owner)["reserved"], 100)
        with self.assertRaises(HTTPException) as error:
            self.configure(users=[{"id": self.owner, "balance": 500}])
        self.assertEqual(error.exception.detail, "usage_busy")
        self.store.grant(usage.Grant(user_ids=[self.owner], amount=10))
        self.assertEqual(self.store.report(self.owner)["balance"], 10)
        # A failed connection costs nothing. Interrupted generation can still cost tokens.
        self.store.finish(tickets[0], 0, 0, False, False)
        self.store.finish(tickets[1], 12, 20, True, False)
        self.store.finish(tickets[1], 12, 20, True, False)
        report = self.store.report(self.owner)
        self.assertEqual((report["balance"], report["reserved"]), (78, 0))
        self.assertEqual(report["total"], {"calls": 6, "input_tokens": 12, "output_tokens": 20, "tokens": 32})
        self.assertTrue(report["logs"][0]["estimated"])
        self.assertFalse(any(item["success"] for item in report["logs"]))

    def test_holds_expire_and_excess_actual_usage_never_produces_negative_balance(self):
        self.configure(users=[{"id": self.owner, "limited": True, "balance": 100}])
        with patch("app.usage.time.time", return_value=1000):
            ticket = self.begin()
            self.assertEqual(ticket.max_tokens, 80)
            self.assertEqual(self.store.report(self.owner)["balance"], 0)
        with patch("app.usage.time.time", return_value=1000 + usage.RESERVATION_TTL):
            self.assertEqual(self.store.report(self.owner)["balance"], 100)
            self.store.finish(ticket, 20, 40, False, True)
            again = self.begin()
            self.assertEqual(again.max_tokens, 80)
            self.store.finish(again, 60, 80, False, True)
            self.assertEqual(self.store.report(self.owner)["balance"], 0)
            with self.assertRaises(HTTPException):
                self.begin()

    def test_optional_logs_utc_calendar_and_key_privacy(self):
        self.configure(users=[{"id": self.reader, "statistics": True}])
        with patch("app.usage.time.time", return_value=3 * 86400):
            ticket = self.begin(self.reader, channel="api", key=self.key)
            self.assertTrue(ticket.tracking)
            self.assertIsNone(ticket.max_tokens)
            self.assertNotIn(self.key["key"], repr(ticket))
            self.store.finish(ticket, 81, 10, False, True)
        with patch("app.usage.time.time", return_value=5 * 86400):
            self.store.record_call(self.reader, "api", self.key, "GET /documents", True)
            self.store.record_call(self.reader, "mcp", self.key, "search", False)
            report = self.store.report(self.reader, days=3, page=2, page_size=2)
        self.assertEqual(report["total_logs"], 3)
        self.assertEqual(report["balance"], 100000)
        self.assertEqual([d["date"] for d in report["daily"]], ["1970-01-04", "1970-01-05", "1970-01-06"])
        self.assertEqual([d["tokens"] for d in report["daily"]], [91, 0, 0])
        self.assertEqual([d["calls"] for d in report["daily"]], [1, 0, 2])
        self.assertEqual([(k["channel"], k["calls"]) for k in report["keys"]], [("api", 2), ("mcp", 1)])
        self.assertEqual(len(report["logs"]), 1)
        self.assertEqual(report["logs"][0]["key_name"], self.key["name"])
        self.assertNotIn(self.key["key"], json.dumps(report))
        self.assertNotIn("digest", json.dumps(report))
        self.assertEqual(self.store.report(self.owner)["total_logs"], 0)
        ticket = self.begin(self.reader)
        self.configure(users=[{"id": self.reader, "statistics": False}])
        self.store.finish(ticket, 5, 6, False, True)
        self.store.record_call(self.reader, "mcp", self.key, "search", True)
        self.assertEqual(self.store.report(self.reader)["total_logs"], 3)

    def test_batch_writes_are_atomic_and_deleted_users_leave_no_usage(self):
        for ids in ([self.owner, self.owner], [self.owner, str(uuid4())]):
            with self.assertRaises(HTTPException):
                self.store.grant(usage.Grant(user_ids=ids, amount=10))
        with self.assertRaises(HTTPException):
            self.configure(users=[{"id": self.owner, "balance": 999}, {"id": "missing", "balance": 4}])
        self.assertEqual(self.store.report(self.owner)["balance"], 100000)
        self.store.grant(usage.Grant(user_ids=[self.owner, self.reader], amount=100))
        self.assertEqual([u["balance"] for u in self.store.admin(MODELS)["users"]], [100100, 100100])
        self.configure(users=[{"id": self.reader, "statistics": True, "limited": True}])
        ticket = self.begin(self.reader)
        self.store.record_call(self.reader, "api", self.key, "search", True)
        with self.accounts.connection(write=True) as db:
            db.execute("DELETE FROM admins WHERE id = ?", (self.reader,))
        self.store.finish(ticket, 1, 2, False, True)
        with self.accounts.connection() as db:
            for table in ("usage_events", "usage_reservations", "usage_accounts"):
                self.assertFalse(db.execute(f"SELECT 1 FROM {table} WHERE user_id=?", (self.reader,)).fetchone())
        with self.assertRaises(HTTPException):
            self.begin(self.reader)

    def test_independent_admin_permission_and_personal_only_reports(self):
        app = FastAPI()
        app.state.workspace = SimpleNamespace(models=MODELS)
        app.state.usage = self.store
        app.include_router(usage.router)
        actor = {"id": self.reader, "role": "user", "status": "active", "permissions": []}

        @app.middleware("http")
        async def identity(request, call_next):
            if actor:
                request.state.administrator = actor
            return await call_next(request)

        with TestClient(app) as client:
            base = "/api/usage"
            self.configure(users=[{"id": self.owner, "balance": 5}])
            self.assertEqual(client.get(base, params={"user_id": self.owner}).json()["balance"], 100000)
            self.assertEqual(client.get(base + "/admin").status_code, 403)
            actor.update(role="admin", permissions=["users"])
            self.assertEqual(client.get(base + "/admin").status_code, 403)
            self.assertEqual(client.post(base + "/grant", json={"user_ids": [self.owner], "amount": 1}).status_code, 403)
            actor.update(permissions=["usage"])
            admin = client.get(base + "/admin").raise_for_status().json()
            self.assertEqual(len(admin["users"]), 2)
            self.assertNotIn("email", admin["users"][0])
            client.put(base + "/settings", json={"defaults": {"balance": 1000}}).raise_for_status()
            result = client.post(base + "/grant", json={"user_ids": [self.owner], "amount": 9})
            self.assertEqual(result.json()["users"][0]["balance"], 14)
            self.assertEqual(client.get(base + "?page_size=101").status_code, 422)
            actor.clear()
            self.assertEqual(client.get(base).status_code, 401)
