"""Server-side SMTP transport and registration policy."""

import json
import re
import smtplib
import ssl
import threading
from email.message import EmailMessage
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from . import auth
from .catalog import atomic_write

router = APIRouter(prefix="/api/settings/mail", include_in_schema=False,
                   dependencies=[Depends(auth.require_permission("users"))])


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["approval", "email"] = "approval"
    host: str = Field(default="", max_length=253)
    port: int = Field(default=465, ge=1, le=65535)
    security: Literal["ssl", "starttls"] = "ssl"
    sender: str = Field(default="", max_length=254)
    username: str = Field(default="", max_length=254)
    password: SecretStr | None = None


class DeliveryTest(BaseModel):
    recipient: str = Field(max_length=254)
    settings: Settings


class Mail:
    def __init__(self, root):
        self.path = root / "config" / "mail.json"
        self.lock = threading.RLock()
        if self.path.is_symlink() or self.path.parent.is_symlink():
            raise ValueError("Unsafe mail settings path")
        self.config = Settings().model_dump(exclude={"password"})
        if self.path.exists():
            self.path.chmod(0o600)
            self.config = json.loads(self.path.read_text("utf-8"))

    def mode(self):
        return self.config["mode"]

    def public(self):
        current = self.config
        return {**{k: v for k, v in current.items() if k != "password"},
                "password_set": bool(current.get("password"))}

    def prepare(self, form, *, test=False):
        current = self.config
        data = form.model_dump(exclude={"password"})
        for key in ("host", "sender", "username"):
            data[key] = data[key].strip()
        if not any(data[k] for k in ("host", "sender", "username")) and not test and form.mode == "approval":
            return data
        if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?", data["host"]) or not data["sender"]:
            raise HTTPException(400, "mail_not_configured")
        data["sender"] = auth.email_address(data["sender"])
        secret = form.password.get_secret_value() if form.password is not None else ""
        # A saved password must never be forwarded to a different SMTP server or account.
        if form.password is None and all(data[k] == current[k] for k in ("host", "port", "security", "username")):
            secret = current.get("password", "")
        if bool(data["username"]) != bool(secret) or not data["username"].isascii() or len(secret) > 1024:
            raise HTTPException(400, "mail_credentials")
        if any(c in secret + data["username"] for c in "\r\n\x00"):
            raise HTTPException(400, "mail_credentials")
        return {**data, "password": secret}

    def save(self, form):
        with self.lock:
            if self.path.is_symlink() or self.path.parent.is_symlink():
                raise OSError("Unsafe mail settings path")
            data = self.prepare(form)
            atomic_write(self.path, json.dumps(data, ensure_ascii=False).encode())
            self.config = data
            return self.public()

    def send_code(self, email, code):
        if self.mode() != "email":
            raise HTTPException(503, "mail_not_configured")
        self.deliver(self.config, email, "BlueKatt-Rag 登录邮箱验证 / Verify your email",
                     f"你的注册验证码为 {code}，10 分钟内有效。请勿转发。若未申请注册，请忽略本邮件。\n\n"
                     f"Your registration code is {code}. It expires in 10 minutes. "
                     "Keep it private. Ignore this email if you did not request it.")

    @staticmethod
    def deliver(config, recipient, subject, text):
        if not config.get("host") or not config.get("sender"):
            raise HTTPException(503, "mail_not_configured")
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = config["sender"], auth.email_address(recipient), subject
        msg.set_content(text)
        context = ssl.create_default_context()
        args = (config["host"], config["port"])
        try:
            direct = config["security"] == "ssl"
            connection = (smtplib.SMTP_SSL(*args, timeout=12, context=context) if direct
                          else smtplib.SMTP(*args, timeout=12))
            with connection:
                if not direct:
                    connection.starttls(context=context)
                if config["username"]:
                    connection.login(config["username"], config["password"])
                connection.send_message(msg)
        except (OSError, ValueError, smtplib.SMTPException, UnicodeError) as exc:
            raise HTTPException(502, "email_send_failed") from exc


@router.get("")
def mail_settings(request: Request):
    return request.app.state.mail.public()


@router.put("")
def save_settings(body: Settings, request: Request):
    state = request.app.state
    before = state.mail.mode()
    result = state.mail.save(body)
    if result["mode"] != before:
        state.accounts.clear_verifications()
    return result


@router.post("/test", status_code=204)
def test_delivery(body: DeliveryTest, request: Request):
    mail = request.app.state.mail
    mail.deliver(mail.prepare(body.settings, test=True), body.recipient, "BlueKatt-Rag SMTP 测试 / SMTP test",
                 "你的知识库已成功发送测试邮件。\n\nYour knowledge base sent this test successfully.")
