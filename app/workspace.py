"""Shared settings for the web workspace. Credentials never enter this file."""

import base64
import io
import json
from typing import Literal
from contextlib import contextmanager

from fastapi import APIRouter, Depends, HTTPException, Request
from PIL import Image, ImageOps
from pydantic import BaseModel, ConfigDict, Field

from . import auth
from .catalog import atomic_write, Conflict
from .providers import normalize_base, provider_info

router = APIRouter(prefix="/api", include_in_schema=False)


class Branding(BaseModel):
    language: Literal["zh", "en"] | None = None
    show_attribution: bool = Field(default=True, strict=True)
    model_config = ConfigDict(extra="forbid")
    title: str = Field(max_length=48)
    avatar: str = Field(max_length=2_800_000)


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    provider: str = Field(min_length=1, max_length=32)
    model: str = Field(min_length=1, max_length=160)


class Models(BaseModel):
    model_config = ConfigDict(extra="forbid")
    custom_base_url: str | None = Field(default=None, max_length=2048)
    allowed_models: list[Model] = Field(min_length=1, max_length=50)


class Published(BaseModel):
    library_id: str = Field(min_length=1, max_length=64)


def normalize_avatar(data):
    if not data:
        return ""
    try:
        header, encoded = data.split(",", 1)
        if header not in ("data:image/jpeg;base64", "data:image/png;base64", "data:image/webp;base64"):
            raise ValueError
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) > 2 * 1024 * 1024:
            raise ValueError
        with Image.open(io.BytesIO(raw), formats=["JPEG", "PNG", "WEBP"]) as source:
            if source.width * source.height > 16_000_000:
                raise ValueError
            avatar = ImageOps.fit(ImageOps.exif_transpose(source).convert("RGBA"), (192, 192),
                                  method=Image.Resampling.LANCZOS)
            avatar.info.clear()
            out = io.BytesIO()
            avatar.save(out, "PNG")
        return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()
    except (ValueError, SyntaxError, OSError, Image.DecompressionBombError) as exc:
        raise HTTPException(400, "invalid_avatar") from exc


class Workspace:
    def __init__(self, catalog, default_model):
        self.catalog = catalog
        self.path = catalog.root / "config" / "workspace.json"
        if self.path.is_symlink():
            raise ValueError("Unsafe settings path")
        self.data = json.loads(self.path.read_text("utf-8")) if self.path.exists() else {}
        self.default_model = default_model

    @property
    def providers(self):
        return provider_info(self.default_model, self.data.get("custom_base_url"))

    def model_settings(self, request):
        result = {"allowed_models": self.models, "providers": self.providers}
        actor = getattr(request.state, "administrator", None)
        if actor and not getattr(request.state, "developer_key", None) and "models" in actor["permissions"]:
            result["custom_base_url"] = self.data.get("custom_base_url", "")
        return result

    def initialize(self, values):
        changes = {"branding": {**validate_brand(values), "show_attribution": True}}
        selected = None
        item = values.model
        if item is not None:
            if item.custom_base_url:
                base = normalize_base(item.custom_base_url)
                if item.provider != "custom" or not base:
                    raise HTTPException(400, "invalid_base_url")
                changes["custom_base_url"] = base
            info = provider_info(self.default_model, changes.get("custom_base_url"))
            provider = info.get(item.provider)
            if not provider or not provider["origin"] or not item.model.isprintable():
                raise HTTPException(400, "invalid_model")
            # On a new deployment, only the explicitly configured model is published.
            primary = {"provider": item.provider, "model": item.model}
            changes["allowed_models"] = [primary]
            selected = {**primary, "endpoint_id": provider["endpoint_id"]}
        self.save(**changes)
        return selected

    def save(self, **changes):
        with self.catalog.lock:
            if self.path.is_symlink() or self.path.parent.is_symlink():
                raise OSError("Unsafe settings path")
            updated = {**self.data, **changes}
            atomic_write(self.path, json.dumps(updated, ensure_ascii=False).encode())
            self.data = updated

    @property
    def active(self):
        return self.data.get("library_id", "default")

    @property
    def models(self):
        providers = self.providers
        if "allowed_models" in self.data:
            return [m for m in self.data["allowed_models"] if providers.get(m["provider"], {}).get("origin")]
        return [{"provider": k, "model": p["model"]} for k, p in providers.items() if p["origin"] and p["model"]]

    def check_model(self, provider, model):
        selected = self.providers.get(provider)
        if not selected or not selected["origin"]:
            raise HTTPException(400, "当前模型服务未配置，请检查模型设置。")
        name = selected["model"] if model is None else model.strip()
        if {"provider": provider, "model": name} not in self.models:
            raise HTTPException(403, "model_not_allowed")

    def rights(self, user, lib):
        if user["role"] == "admin":
            return user["permissions"]
        grants = user.get("library_grants")
        if grants is not None:
            return grants.get(lib, [])
        return user["permissions"] if lib == self.active else []

    def libraries(self, request):
        with self.catalog.lock:
            key = getattr(request.state, "developer_key", None)
            user = auth.require_user(request)
            result = []
            for item in self.catalog.libraries():
                rights = self.rights(user, item["id"])
                if key and key["shared"]:
                    result.append(item)
                elif rights or user["role"] == "admin":
                    result.append(item if key else dict(item, active=item["id"] == self.active,
                                                        rights=list(rights)))
            return result

    @contextmanager
    def visible(self, request, library_id=None, doc_id=None, actions=("search",)):
        with self.catalog.lock:
            key = getattr(request.state, "developer_key", None)
            if not (key and key["shared"]):
                user = auth.require_user(request)
                source = self.catalog.docs.get(str(doc_id)) if doc_id else None
                if doc_id and (not source or not self.rights(user, source["library_id"])):
                    raise HTTPException(404, "文档不存在")
                lib = source["library_id"] if source else library_id
                rights = self.rights(user, lib)
                if not rights:
                    raise HTTPException(403, "library_not_allowed")
                if not set(actions).intersection(rights):
                    raise HTTPException(403, "permission_denied")
                if source and library_id and library_id != lib:
                    if "delete" not in rights or "upload" not in self.rights(user, library_id):
                        raise HTTPException(403, "library_not_allowed")
            yield self.catalog

    def remove_library(self, library_id):
        with self.catalog.lock:
            if library_id == self.active:
                raise Conflict("请先切换当前知识库")
            self.catalog.remove_library(library_id)


def validate_brand(body):
    title = body.title.strip()
    if title and not title.isprintable():
        raise HTTPException(400, "invalid_title")
    return {"title": title, "avatar": normalize_avatar(body.avatar), "language": body.language or "zh"}


@router.get("/branding")
def branding(request: Request):
    return {"title": "", "avatar": "", "language": "zh", "show_attribution": True,
            **request.app.state.workspace.data.get("branding", {})}


@router.put("/settings/branding", dependencies=[Depends(auth.require_permission("branding"))])
def update_brand(body: Branding, request: Request):
    brand = validate_brand(body)
    workspace = request.app.state.workspace
    with workspace.catalog.lock:
        # Older clients only send the fields available in their settings form.
        current = branding(request)
        if body.language is None:
            brand["language"] = current["language"]
        brand["show_attribution"] = (body.show_attribution if "show_attribution" in body.model_fields_set
                                     else current["show_attribution"])
        workspace.save(branding=brand)
    return brand


@router.put("/settings/library", dependencies=[Depends(auth.require_permission("libraries"))])
def publish(body: Published, request: Request):
    workspace = request.app.state.workspace
    with workspace.catalog.lock:
        if body.library_id not in workspace.catalog.libs:
            raise LookupError("知识库不存在")
        workspace.save(library_id=body.library_id)
        return body


@router.put("/settings/models", dependencies=[Depends(auth.require_permission("models"))])
def configure_models(body: Models, request: Request):
    workspace = request.app.state.workspace
    changes = body.model_dump(exclude={"custom_base_url"})
    if body.custom_base_url is not None:
        custom = normalize_base(body.custom_base_url)
        if not custom:
            raise HTTPException(400, "invalid_base_url")
        changes["custom_base_url"] = custom
    providers = provider_info(workspace.default_model, changes.get("custom_base_url", workspace.data.get("custom_base_url")))
    seen = set()
    for item in body.allowed_models:
        pair = (item.provider, item.model)
        if pair in seen or not providers.get(item.provider, {}).get("origin") or not item.model.isprintable():
            raise HTTPException(400, "invalid_model")
        seen.add(pair)
    workspace.save(**changes)
    return workspace.model_settings(request)
