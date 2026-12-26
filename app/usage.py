"""Per-account token balances, short-lived reservations and opt-in usage logs."""

import re
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from . import auth

RESERVATION_TTL = 3600
MAX_BALANCE = 10**12
router = APIRouter(prefix="/api/usage", include_in_schema=False)


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Controls(Input):
    statistics: bool | None = None
    limited: bool | None = None
    balance: int | None = Field(default=None, ge=0, le=MAX_BALANCE)


class Member(Controls):
    id: str = Field(min_length=1, max_length=64)


class ModelLimit(Input):
    provider: str = Field(min_length=1, max_length=32)
    model: str = Field(min_length=1, max_length=160)
    max_tokens: int | None = Field(ge=1, le=1_000_000)


class Settings(Input):
    defaults: Controls | None = None
    apply_existing: bool = False
    users: list[Member] = Field(default_factory=list, max_length=1000)
    models: list[ModelLimit] = Field(default_factory=list, max_length=50)


class Grant(Input):
    user_ids: list[str] = Field(min_length=1, max_length=1000)
    amount: int = Field(ge=1, le=MAX_BALANCE)


@dataclass(frozen=True)
class Ticket:
    id: str
    user_id: str
    channel: str
    key_info: tuple
    provider: str
    model: str
    model_limit: int | None
    max_tokens: int | None
    tracking: bool


def key_info(key):
    # Do not retain authorization headers, raw credentials or key digests.
    if not key:
        return None, None, None
    return tuple(re.sub(r"dw_[A-Za-z0-9_-]{43}", "[redacted]", str(key.get(field) or ""))[:length]
                 for field, length in (("id", 64), ("name", 48), ("prefix", 11)))


def controls(row):
    return {"statistics": bool(row["statistics"]), "limited": bool(row["limited"]), "balance": row["balance"]}


def timestamp(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat(timespec="seconds")


def log(db, user_id, channel, info, action, success, provider=None, model=None,
        input_tokens=0, output_tokens=0, estimated=False):
    db.execute("""INSERT INTO usage_events
                  (user_id, created_at, channel, key_id, key_name, prefix, action, success,
                   provider, model, input_tokens, output_tokens, estimated)
                  VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
               (user_id, timestamp(time.time()), channel, *info, action[:120], success,
                provider, model, input_tokens, output_tokens, estimated))


TOTALS = """count(*) AS calls, coalesce(sum(input_tokens),0) AS input_tokens,
            coalesce(sum(output_tokens),0) AS output_tokens, coalesce(sum(input_tokens+output_tokens),0) AS tokens"""
ACCOUNT = """
    SELECT a.id, a.username, a.role, a.owner, u.statistics, u.limited,
           max(0, u.balance-coalesce(r.held,0)) AS balance, coalesce(r.held,0) AS reserved
    FROM usage_accounts u JOIN admins a ON u.user_id = a.id
    LEFT JOIN (SELECT user_id, sum(held) AS held FROM usage_reservations
               WHERE expires > ? GROUP BY user_id) r ON r.user_id = u.user_id
    WHERE a.status = 'active'
"""


class Usage:
    def __init__(self, accounts: auth.Accounts):
        self.accounts = accounts
        with accounts.connection() as db:
            db.executescript("""
                BEGIN IMMEDIATE;
                CREATE TABLE IF NOT EXISTS usage_defaults (
                    id INTEGER PRIMARY KEY CHECK (id = 1), statistics INTEGER NOT NULL,
                    limited INTEGER NOT NULL, balance INTEGER NOT NULL CHECK (balance >= 0)
                );
                INSERT OR IGNORE INTO usage_defaults VALUES (1, 0, 0, 100000);
                CREATE TABLE IF NOT EXISTS usage_accounts (
                    user_id TEXT PRIMARY KEY REFERENCES admins(id) ON DELETE CASCADE,
                    statistics INTEGER NOT NULL, limited INTEGER NOT NULL,
                    balance INTEGER NOT NULL CHECK (balance >= 0)
                );
                CREATE TRIGGER IF NOT EXISTS usage_enroll AFTER INSERT ON admins BEGIN
                    INSERT INTO usage_accounts SELECT NEW.id, statistics, limited, balance FROM usage_defaults;
                END;
                INSERT OR IGNORE INTO usage_accounts
                    SELECT a.id, d.statistics, d.limited, d.balance FROM admins a CROSS JOIN usage_defaults d;
                CREATE TABLE IF NOT EXISTS usage_models (
                    provider TEXT NOT NULL, model TEXT NOT NULL, max_tokens INTEGER NOT NULL,
                    PRIMARY KEY (provider, model)
                );
                CREATE TABLE IF NOT EXISTS usage_reservations (
                    id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES usage_accounts(user_id) ON DELETE CASCADE,
                    held INTEGER NOT NULL, statistics INTEGER NOT NULL, expires INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS usage_expiry ON usage_reservations(expires);
                CREATE INDEX IF NOT EXISTS usage_holds ON usage_reservations(user_id);
                CREATE TABLE IF NOT EXISTS usage_events (
                    id INTEGER PRIMARY KEY, user_id TEXT NOT NULL REFERENCES usage_accounts(user_id) ON DELETE CASCADE,
                    created_at TEXT NOT NULL, channel TEXT NOT NULL, key_id TEXT, key_name TEXT, prefix TEXT,
                    action TEXT NOT NULL, success INTEGER NOT NULL, provider TEXT, model TEXT,
                    input_tokens INTEGER NOT NULL, output_tokens INTEGER NOT NULL, estimated INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS usage_history ON usage_events(user_id, id);
                CREATE INDEX IF NOT EXISTS usage_dates ON usage_events(user_id, created_at);
            """)
            db.execute("DELETE FROM usage_reservations WHERE expires <= ?", (int(time.time()),))

    def begin(self, user_id, channel, key, provider, model, prompt_tokens):
        if type(prompt_tokens) is not int or prompt_tokens < 0:
            raise ValueError("Invalid prompt token estimate")
        info = key_info(key)
        with self.accounts.connection(write=True) as db:
            now = int(time.time())
            db.execute("DELETE FROM usage_reservations WHERE expires <= ?", (now,))
            row = db.execute(ACCOUNT + " AND a.id = ?", (now, user_id)).fetchone()
            if not row:
                raise HTTPException(403, "permission_denied")
            limit = db.execute("SELECT max_tokens FROM usage_models WHERE provider = ? AND model = ?",
                               (provider, model)).fetchone()
            model_limit = max_tokens = limit[0] if limit else None
            held = 0
            if row["limited"]:
                available = row["balance"] - prompt_tokens
                if available <= 0:
                    if row["statistics"]:
                        log(db, user_id, channel, info, "chat", False, provider, model)
                    db.commit()
                    raise HTTPException(429, "quota_exhausted")
                max_tokens = min(model_limit, available) if model_limit is not None else available
                held = prompt_tokens + max_tokens
            tracking = bool(row["statistics"] or row["limited"])
            ticket = Ticket(uuid4().hex, user_id, channel, info, provider, model, model_limit, max_tokens, tracking)
            if tracking:
                # The stored balance is only debited at settlement. Concurrent calls
                # see the unreserved portion, and an abandoned hold expires on its own.
                db.execute("INSERT INTO usage_reservations VALUES (?, ?, ?, ?, ?)",
                           (ticket.id, user_id, held, row["statistics"], now + RESERVATION_TTL))
            return ticket

    def finish(self, ticket, input_tokens, output_tokens, estimated, success):
        """Settle once. A failed or interrupted stream can still have billable tokens."""
        if not ticket.tracking:
            return
        if any(type(n) is not int or not 0 <= n <= MAX_BALANCE for n in (input_tokens, output_tokens)):
            raise ValueError("Invalid token count")
        with self.accounts.connection(write=True) as db:
            row = db.execute("""SELECT r.held, r.expires, r.statistics AND u.statistics AS keep
                                FROM usage_reservations r JOIN usage_accounts u ON r.user_id = u.user_id
                                WHERE r.id = ? AND r.user_id = ?""", (ticket.id, ticket.user_id)).fetchone()
            if not row:
                return
            db.execute("DELETE FROM usage_reservations WHERE id = ?", (ticket.id,))
            if row["expires"] <= time.time():
                return
            if row["held"]:
                db.execute("UPDATE usage_accounts SET balance = max(0, balance - ?) WHERE user_id = ?",
                           (input_tokens + output_tokens, ticket.user_id))
            if row["keep"]:
                log(db, ticket.user_id, ticket.channel, ticket.key_info, "chat", success, ticket.provider,
                    ticket.model, input_tokens, output_tokens, estimated)

    def record_call(self, user_id, channel, key, action, success):
        with self.accounts.connection(write=True) as db:
            if db.execute("SELECT 1 FROM usage_accounts WHERE user_id = ? AND statistics = 1", (user_id,)).fetchone():
                log(db, user_id, channel, key_info(key), action, success)

    def report(self, user_id, page=1, page_size=20, days=14):
        with self.accounts.connection() as db:
            db.execute("BEGIN")
            now = int(time.time())
            row = db.execute(ACCOUNT + " AND a.id = ?", (now, user_id)).fetchone()
            if not row:
                raise HTTPException(403, "permission_denied")
            first = datetime.fromtimestamp(now, timezone.utc).date() - timedelta(days=days - 1)
            total = dict(db.execute(f"SELECT {TOTALS} FROM usage_events WHERE user_id = ?", (user_id,)).fetchone())
            by_day = {entry["date"]: dict(entry) for entry in db.execute(
                f"""SELECT substr(created_at,1,10) AS date, {TOTALS} FROM usage_events
                    WHERE user_id = ? AND created_at >= ? GROUP BY date""", (user_id, first.isoformat()))}
            dates = ((first + timedelta(days=i)).isoformat() for i in range(days))
            daily = [by_day.get(day, {"date": day, "calls": 0, "tokens": 0, "input_tokens": 0, "output_tokens": 0})
                     for day in dates]
            keys = [dict(item) for item in db.execute(
                f"""SELECT channel, key_id, key_name, prefix, {TOTALS} FROM usage_events WHERE user_id = ?
                    GROUP BY channel, key_id, key_name, prefix ORDER BY tokens DESC, calls DESC""", (user_id,))]
            logs = [dict(entry, estimated=bool(entry["estimated"]), success=bool(entry["success"]))
                    for entry in db.execute("""
                        SELECT id, created_at, channel, key_id, key_name, prefix, action, success, provider, model,
                               input_tokens, output_tokens, input_tokens + output_tokens AS tokens, estimated
                        FROM usage_events WHERE user_id = ? ORDER BY id DESC LIMIT ? OFFSET ?
                    """, (user_id, page_size, (page-1) * page_size))]
            return {**controls(row), "reserved": row["reserved"], "total": total, "daily": daily, "keys": keys,
                    "logs": logs, "page": page, "page_size": page_size, "total_logs": total["calls"]}

    def admin(self, models):
        with self.accounts.connection() as db:
            db.execute("BEGIN")
            defaults = controls(db.execute("SELECT * FROM usage_defaults").fetchone())
            users = [dict(row, **controls(row), owner=bool(row["owner"]))
                     for row in db.execute(ACCOUNT + " ORDER BY a.rowid", (int(time.time()),))]
            caps = {(r["provider"], r["model"]): r["max_tokens"] for r in db.execute("SELECT * FROM usage_models")}
            return {"defaults": defaults, "users": users, "models": [
                {**m, "max_tokens": caps.get((m["provider"], m["model"]))} for m in models
            ]}

    def configure(self, body: Settings, models):
        if not (body.defaults or body.users or body.models) or (body.apply_existing and not body.defaults):
            raise HTTPException(400, "invalid_usage")
        if len({u.id for u in body.users}) != len(body.users):
            raise HTTPException(400, "invalid_usage")
        allowed = {(m["provider"], m["model"]) for m in models}
        chosen = {(m.provider, m.model) for m in body.models}
        if not chosen.issubset(allowed) or len(chosen) != len(body.models):
            raise HTTPException(400, "invalid_model")
        with self.accounts.connection(write=True) as db:
            if body.defaults:
                d = body.defaults
                db.execute("""UPDATE usage_defaults SET statistics=coalesce(?, statistics),
                              limited=coalesce(?, limited), balance=coalesce(?, balance)""",
                           (d.statistics, d.limited, d.balance))
                if body.apply_existing:
                    db.execute("""UPDATE usage_accounts SET statistics=coalesce(?, statistics),
                                  limited=coalesce(?, limited)""", (d.statistics, d.limited))
            for u in body.users:
                if u.balance is not None and db.execute(
                    "SELECT 1 FROM usage_reservations WHERE user_id = ? AND held > 0 AND expires > ?",
                    (u.id, int(time.time())),
                ).fetchone():
                    raise HTTPException(409, "usage_busy")
                changed = db.execute("""UPDATE usage_accounts SET statistics=coalesce(?, statistics),
                                        limited=coalesce(?, limited), balance=coalesce(?, balance)
                                        WHERE user_id = ? AND user_id IN (SELECT id FROM admins WHERE status='active')""",
                                     (u.statistics, u.limited, u.balance, u.id))
                if not changed.rowcount:
                    raise HTTPException(404, "admin_not_found")
            for m in body.models:
                if m.max_tokens is None:
                    db.execute("DELETE FROM usage_models WHERE provider=? AND model=?", (m.provider, m.model))
                else:
                    db.execute("INSERT OR REPLACE INTO usage_models VALUES (?,?,?)", (m.provider, m.model, m.max_tokens))

    def grant(self, body: Grant):
        if len(set(body.user_ids)) != len(body.user_ids):
            raise HTTPException(400, "invalid_usage")
        with self.accounts.connection(write=True) as db:
            for user_id in body.user_ids:
                changed = db.execute("""UPDATE usage_accounts SET balance=balance+?
                                        WHERE user_id=? AND balance <= ? AND user_id IN
                                        (SELECT id FROM admins WHERE status='active')""",
                                     (body.amount, user_id, MAX_BALANCE - body.amount))
                if not changed.rowcount:
                    raise HTTPException(400, "invalid_usage")


@router.get("")
def my_usage(request: Request, page: int = Query(1, ge=1, le=10**9), page_size: int = Query(20, ge=1, le=100),
             days: int = Query(14, ge=1, le=90), user=Depends(auth.require_user)):
    return request.app.state.usage.report(user["id"], page, page_size, days)


manage = Depends(auth.require_permission("usage"))


@router.get("/admin", dependencies=[manage])
def usage_admin(request: Request):
    return request.app.state.usage.admin(request.app.state.workspace.models)


@router.put("/settings", dependencies=[manage])
def usage_settings(body: Settings, request: Request):
    request.app.state.usage.configure(body, request.app.state.workspace.models)
    return usage_admin(request)


@router.post("/grant", dependencies=[manage])
def grant_tokens(body: Grant, request: Request):
    request.app.state.usage.grant(body)
    return usage_admin(request)
