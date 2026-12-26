"""Server-controlled OpenAI-compatible endpoints and per-provider credentials."""

import hashlib
import os
from dataclasses import dataclass

import httpx


@dataclass(frozen=True)
class Provider:
    id: str
    name: str
    base: str
    model: str
    auth: str = "required"

    @property
    def endpoint_id(self) -> str:
        return hashlib.sha256(self.base.encode()).hexdigest()[:24]


def normalize_base(raw: str) -> str:
    # A custom endpoint is configured by the operator, never supplied in chat JSON.
    raw = raw.strip().rstrip("/")
    if any(c.isspace() or not c.isprintable() for c in raw):
        return ""
    try:
        url = httpx.URL(raw)
    except httpx.InvalidURL:
        return ""
    if (url.scheme not in ("http", "https") or not url.host or url.userinfo
            or url.query or url.fragment or "?" in raw or "#" in raw or "\\" in raw):
        return ""
    return str(url).removesuffix("/chat/completions")


DEEPSEEK = Provider("deepseek", "DeepSeek", "https://api.deepseek.com", "deepseek-v4-flash")


def _providers(default_model: str, custom_base: str | None = None) -> dict[str, Provider]:
    return {entry.id: entry for entry in (
        Provider("deepseek", "DeepSeek", DEEPSEEK.base, default_model),
        Provider("openai", "OpenAI", "https://api.openai.com/v1", "gpt-5.4-mini"),
        Provider("qwen", "通义千问 · 北京", "https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen-plus"),
        Provider("siliconflow", "硅基流动", "https://api.siliconflow.cn/v1", "Pro/zai-org/GLM-5.1"),
        Provider("ollama", "Ollama", normalize_base(os.getenv("OLLAMA_BASE_URL", "http://host.docker.internal:11434/v1")),
                 os.getenv("OLLAMA_MODEL", "qwen3:8b").strip(), "none"),
        Provider("custom", "自定义 · OpenAI 兼容", normalize_base(os.getenv("CUSTOM_BASE_URL", "") if custom_base is None else custom_base),
                 os.getenv("CUSTOM_MODEL", "").strip(), "optional"),
    )}


def provider_info(default_model: str, custom_base: str | None = None) -> dict:
    # Only expose the origin, as a deployment's URL path could contain private data.
    return {
        p.id: {"name": p.name, "model": p.model, "auth": p.auth, "endpoint_id": p.endpoint_id,
               "origin": str(httpx.URL(p.base).copy_with(path="")) if p.base else ""}
        for p in _providers(default_model, custom_base).values()
    }


def resolve_chat(provider: str, model: str | None, authorization: str,
                 default_model: str, server_key: str, endpoint_id: str | None = None,
                 custom_base: str | None = None) -> dict:
    from fastapi import HTTPException

    target = _providers(default_model, custom_base).get(provider)
    if not target or not target.base:
        raise HTTPException(400, "当前模型服务未配置，请检查模型设置。")
    if (provider == "custom" or endpoint_id is not None) and endpoint_id != target.endpoint_id:
        raise HTTPException(409, "模型服务地址已变更，请刷新页面并重新确认 API 设置。")
    selected = (target.model if model is None else model).strip()
    if not selected or len(selected) > 160 or not selected.isprintable():
        raise HTTPException(400, "请填写有效的模型名称。")
    key = authorization[7:].strip() if authorization.lower().startswith("bearer ") else ""
    if target.auth == "none":
        key = ""
    elif provider == "deepseek" and not key:
        key = server_key
    if not key and target.auth == "required":
        raise HTTPException(401, f"请先填写 {target.name} API Key。")
    return {"provider": target, "model": selected, "api_key": key}
