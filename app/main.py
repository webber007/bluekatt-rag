import hashlib
import json
import os
from contextlib import asynccontextmanager, nullcontext
from pathlib import Path
from typing import Literal
from urllib.parse import quote
from uuid import UUID

import anyio
import httpx
from fastapi import APIRouter, Depends, FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from . import auth, mail, model_keys, model_proxy, usage, workspace
from .reverse_proxy import ReverseProxy
from .access import AccessKeys, resolve_key
from .agent_mcp import MCPGateway, run_mcp
from .api_docs import add_english_docs
from .catalog import Catalog, Conflict, MAX_BYTES, public
from .providers import resolve_chat
from .deepseek import DeepSeekError, Meter, generate
from .library import Library
from .textprep import clean_filename, decode_txt, prepare_note

STATIC = Path(__file__).parent / "static"
MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash")
SERVER_KEY = os.getenv("DEEPSEEK_API_KEY", "").strip()
COLLECTION = "dawang_v1"
DATA_DIR = Path(os.getenv("DATA_DIR", str(STATIC.parents[1] / "data")))


def asset_version(directory: Path) -> str:
    """Give the entry script and its relative imports the same versioned URL prefix."""
    digest = hashlib.sha256()
    for path in sorted(directory.iterdir()):
        if path.is_file():
            digest.update(path.name.encode() + b"\0")
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()[:16]


ASSETS = f"/assets/{asset_version(STATIC)}"
INDEX = (STATIC / "index.html").read_text(encoding="utf-8").replace("/static/", f"{ASSETS}/")


@asynccontextmanager
async def lifespan(app: FastAPI):
    url = os.getenv("QDRANT_URL", "http://localhost:6333")
    library = Library(url, COLLECTION)
    await run_in_threadpool(library.start)
    app.state.library = library
    try:
        app.state.catalog = Catalog(DATA_DIR, library)
        legacy_url = url if COLLECTION == "dawang_v1" else None
        await run_in_threadpool(app.state.catalog.start, legacy_url)
        app.state.access = await run_in_threadpool(AccessKeys, DATA_DIR)
        app.state.accounts = await run_in_threadpool(auth.Accounts, DATA_DIR)
        app.state.proxies = await run_in_threadpool(model_proxy.ModelProxies, DATA_DIR)
        app.state.usage = await run_in_threadpool(usage.Usage, app.state.accounts)
        app.state.workspace = await run_in_threadpool(workspace.Workspace, app.state.catalog, MODEL)
        app.state.mail = await run_in_threadpool(mail.Mail, DATA_DIR)
        async with (
            httpx.AsyncClient(trust_env=False, timeout=httpx.Timeout(120, connect=12)) as client,
            run_mcp(app.state.catalog, app.version) as mcp_apps,
        ):
            app.state.mcp_apps = mcp_apps
            app.state.deepseek = client
            yield
    finally:
        await run_in_threadpool(library.close)


app = FastAPI(
    title="大蓝猫知识库 · BlueKatt-Rag API", version="0.4.2", lifespan=lifespan,
    license_info={"name": "Apache License 2.0", "identifier": "Apache-2.0"},
    description="在「设置 → 开发接口」创建密钥，点 Authorize 输入 dw_ 开头的密钥。"
                "个人密钥仅可访问当前知识库，并受账号权限限制。全库密钥按授权范围访问所有知识库。"
                "调用模型时可另用 X-Model-Key 传模型密钥。",
)
static_files = StaticFiles(directory=STATIC)
app.mount(ASSETS, static_files, name="assets")
app.mount("/static", static_files, name="static")  # Old tabs may still use these URLs.
add_english_docs(app)
app.include_router(auth.router)
app.include_router(auth.private)
app.include_router(workspace.router)
app.include_router(usage.router)
app.include_router(model_keys.router)
app.include_router(model_proxy.router)
app.include_router(mail.router)
app.add_route("/mcp", MCPGateway(), include_in_schema=False)


@app.middleware("http")
async def protect_local(request: Request, call_next):
    origin = request.headers.get("origin")
    if request.method not in ("GET", "HEAD") and (
        request.headers.get("sec-fetch-site") == "cross-site"
        or (origin and origin != str(request.base_url).rstrip("/"))
    ):
        return JSONResponse({"detail": "不允许跨站请求"}, 403)
    raw_path = request.scope["path"]
    if raw_path.startswith("/api/") and not raw_path.startswith("/api/v1/"):
        if raw_path not in auth.PUBLIC and raw_path not in ("/api/branding", "/api/setup/providers"):
            # Reject before parsing any request body, including multipart uploads.
            try:
                request.state.administrator = await run_in_threadpool(request.app.state.accounts.require_user, request)
            except HTTPException as exc:
                return JSONResponse({"detail": exc.detail}, exc.status_code,
                                    headers={"Cache-Control": "no-store"})
        if request.method in {"POST", "PUT", "PATCH"} and (
            raw_path.startswith(("/api/admins", "/api/settings/", "/api/usage/"))
            or (raw_path.startswith("/api/auth/") and raw_path != "/api/auth/logout")
        ):
            limit = 8192
            if raw_path in ("/api/settings/branding", "/api/auth/setup"):
                limit = 2_820_000
            elif raw_path == "/api/settings/models":
                limit = 131072
            if raw_path.startswith("/api/usage/"):
                limit = 262144
            length = request.headers.get("content-length", "0")
            content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
            if (content_type != "application/json" or not length.isdecimal()
                    or len(length) > 7 or int(length) > limit):
                return JSONResponse({"detail": "invalid_request"}, 422,
                                    headers={"Cache-Control": "no-store"})
    path = raw_path.replace("/api/v1/", "/api/", 1)
    if path in ("/api/documents", "/api/notes"):
        length = request.headers.get("content-length", "0")
        if path == "/api/notes":
            # Even 4,000 JSON-escaped non-BMP characters fit within 64 KiB.
            if not length.isdecimal() or int(length) > 65536:
                return JSONResponse({"detail": "每条知识不能超过 4000 字"}, 413)
        elif not length.isdecimal() or int(length) > MAX_BYTES + 65536:
            return JSONResponse({"detail": "文件不能超过 5 MB"}, 413)
    if request.method == "PUT" and path.startswith("/api/documents/"):
        length = request.headers.get("content-length", "0")
        if not length.isdecimal() or int(length) > MAX_BYTES * 6 + 4096:
            return JSONResponse({"detail": "文件不能超过 5 MB"}, 413)
    response = await call_next(request)
    key = getattr(request.state, "developer_key", None)
    if raw_path.startswith("/api/v1/") and key and request.scope.get("endpoint") is not api_chat:
        await run_in_threadpool(request.app.state.usage.record_call, request.state.administrator["id"],
                                "api", key, request.scope["endpoint"].__name__, response.status_code < 400)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    if raw_path == "/":
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
        )
    if raw_path in ("/", "/mcp") or raw_path.startswith(("/api/", "/static/")):
        response.headers["Cache-Control"] = "no-store"
    return response


app.add_middleware(ReverseProxy)


@app.exception_handler(RequestValidationError)
async def validation_failure(request, exc):
    # Avoid echoing request bodies or misplaced credentials.
    if request.scope["path"].startswith(("/api/auth/", "/api/admins", "/api/settings/")):
        return JSONResponse({"detail": "invalid_request"}, 422, headers={"Cache-Control": "no-store"})
    fields = [{"loc": e["loc"], "type": e["type"], "msg": e["msg"]} for e in exc.errors()]
    return JSONResponse({"detail": fields}, 422, headers={"Cache-Control": "no-store"})


@app.exception_handler(httpx.HTTPError)
async def qdrant_failure(request, exc):
    return JSONResponse({"detail": "知识库暂时不可用，请检查 Qdrant 服务。"}, 503)


@app.exception_handler(ValueError)
async def bad_input(request, exc):
    return JSONResponse({"detail": str(exc)}, 409 if isinstance(exc, Conflict) else 400)


@app.exception_handler(LookupError)
async def missing_item(request, exc):
    return JSONResponse({"detail": str(exc)}, 404)


@app.exception_handler(OSError)
async def disk_failure(request, exc):
    return JSONResponse({"detail": "无法读写本地文件，请检查 data 目录权限和可用空间。"}, 500)


@app.get("/", include_in_schema=False)
def index():
    return HTMLResponse(INDEX)


# Management belongs to the local web UI only. It is never part of the versioned router.
class CreateKey(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    scope: Literal["read", "chat", "write"] = "read"


def local_management(request: Request):
    markers = [value for name in ("X-BlueKatt-UI", "X-Damiao-UI", "X-Dawang-UI")
               for value in request.headers.getlist(name)]
    if (markers != ["1"]
            or request.headers.get("authorization")
            or request.headers.get("sec-fetch-site") not in (None, "same-origin", "none")):
        raise HTTPException(403, "请在本机网页的「开发接口」中管理密钥。")


def key_manager(request: Request):
    actor = auth.require_user(request)
    if not {"api", "personal_api"}.intersection(actor["permissions"]):
        raise HTTPException(403, "permission_denied")
    return actor


management = APIRouter(prefix="/api/access-keys", include_in_schema=False,
                       dependencies=[Depends(local_management)])


@management.get("")
def access_keys(actor=Depends(key_manager)):
    return app.state.access.list(None if "api" in actor["permissions"] else actor["id"])


@management.post("", status_code=201)
def issue_key(body: CreateKey, actor=Depends(key_manager)):
    rights = actor["permissions"]
    shared = "api" in rights
    needs = {"read": {"search"}, "chat": {"chat"}, "write": {"upload", "edit", "delete"}}
    if not shared and not needs[body.scope].intersection(rights):
        raise HTTPException(403, "permission_denied")
    return app.state.access.create(body.name, body.scope, actor["id"], shared)


@management.delete("/{key_id}", status_code=204)
def revoke_key(key_id: UUID, actor=Depends(key_manager)):
    app.state.access.revoke(str(key_id), None if "api" in actor["permissions"] else actor["id"])


app.include_router(management)
bearer = HTTPBearer(scheme_name="BlueKattKey", auto_error=False,
                    description="在本机页面「开发接口」生成 dw_ 开头的访问密钥。")


def require_key(request: Request, bearer_key: HTTPAuthorizationCredentials | None = Depends(bearer)):
    identity = resolve_key(app.state, bearer_key.credentials) if bearer_key and len(request.headers.getlist("authorization")) == 1 else None
    if not identity:
        raise HTTPException(401, "知识库访问密钥缺失、无效或已撤销", headers={"WWW-Authenticate": "Bearer"})
    user, key = identity
    request.state.administrator, request.state.developer_key = user, key
    endpoint = request.scope["endpoint"]
    read = request.method == "GET" or endpoint is search
    if not read and key["scope"] != "write" and not (endpoint is api_chat and key["scope"] == "chat"):
        raise HTTPException(403, "此密钥没有所需权限，请检查开发接口设置。")
    if not key["shared"]:
        permission = {documents: "search", document: "search", download: "search", search: "search",
                      upload: "upload", save_note: "upload", update_document: "edit", delete: "delete", api_chat: "chat"}
        if endpoint not in (health, libraries) and permission.get(endpoint) not in user["permissions"]:
            raise HTTPException(403, "permission_denied")


resources = APIRouter()


@app.get("/healthz", include_in_schema=False)
def health_check():
    library = app.state.library
    if not library.db.get("exists", timeout=2).raise_for_status().json()["result"]["exists"]:
        raise HTTPException(503, "未找到知识库集合，请重启 API 服务。")
    return {"status": "ok"}


@app.get("/api/setup/providers", include_in_schema=False)
def setup_providers():
    with app.state.accounts.connection() as db:
        if db.execute("SELECT 1 FROM admins LIMIT 1").fetchone():
            raise HTTPException(409, "already_initialized")
    return {"providers": app.state.workspace.providers, "key_configured": bool(SERVER_KEY)}


@resources.get("/health", summary="运行状态和可用模型")
def health(request: Request):
    health_check()
    library = app.state.library
    return {"status": "ok", "model": MODEL, "key_configured": bool(SERVER_KEY),
            "embedding": library.status, **app.state.workspace.model_settings(request),
            "active_library": app.state.workspace.active,
            "version": app.version, "skipped_files": len(app.state.catalog.warnings)}


@resources.get("/libraries", summary="列出知识库")
def libraries(request: Request):
    return app.state.workspace.libraries(request)


class LibraryName(BaseModel):
    name: str


@resources.post("/libraries", summary="新建知识库")
def create_library(body: LibraryName, request: Request):
    user = auth.require_user(request)
    catalog = app.state.catalog
    if user["role"] == "admin":
        return catalog.change_library(body.name)
    with catalog.lock, app.state.accounts.connection(write=True) as db:
        user = auth.Accounts.current(db, request)
        if "create_library" not in user["permissions"]:
            raise HTTPException(403, "permission_denied")
        grants = user.get("library_grants", {app.state.workspace.active:
                  [p for p in auth.DOCUMENT_RIGHTS if p in user["permissions"]]})
        item = catalog.change_library(body.name)
        grants[item["id"]] = list(auth.DOCUMENT_RIGHTS)
        permissions = dict.fromkeys(user["permissions"] + list(auth.DOCUMENT_RIGHTS))
        db.execute("UPDATE admins SET library_grants=?, permissions=? WHERE id=?",
                   (json.dumps(grants), " ".join(permissions), user["id"]))
        return item


@resources.put("/libraries/{library_id}", summary="重命名知识库")
def rename_library(library_id: str, body: LibraryName):
    return app.state.catalog.change_library(body.name, library_id)


@resources.delete("/libraries/{library_id}", status_code=204, summary="删除空知识库")
def remove_library(library_id: str):
    app.state.workspace.remove_library(library_id)


@resources.post("/reindex", summary="从本机文件重建全部索引")
def reindex():
    return app.state.catalog.rescan()


def target_library(request, library_id, body=None):
    key = getattr(request.state, "developer_key", None)
    fields = body.model_fields_set if body is not None else request.query_params
    if key and not key["shared"] and "library_id" not in fields:
        workspace = app.state.workspace
        user = auth.require_user(request)
        action = "upload" if request.scope["endpoint"] in (save_note, upload) else "search"
        with workspace.catalog.lock:
            allowed = [lib for lib in workspace.catalog.libs if action in workspace.rights(user, lib)]
            return workspace.active if workspace.active in allowed or not allowed else allowed[0]
    return library_id


@resources.get("/documents", summary="列出库内文档和笔记")
def documents(request: Request, library_id: str = "default"):
    library_id = target_library(request, library_id)
    with app.state.workspace.visible(request, library_id, actions=("search", "edit", "delete")) as catalog:
        return catalog.list(library_id)


@resources.post("/documents", summary="上传 TXT 或 Markdown 文件")
def upload(request: Request, file: UploadFile = File(..., description="TXT 或 Markdown 文档（.txt、.md、.markdown），最大 5 MB"),
           library_id: str = "default"):
    name = clean_filename(file.filename)
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "文件不能超过 5 MB")
    library_id = target_library(request, library_id)
    with app.state.workspace.visible(request, library_id, actions=("upload",)) as catalog:
        return catalog.add(library_id, "file", name, data, decode_txt(data))


class Note(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(description="知识正文，最多 4000 字")
    library_id: str = "default"


@resources.post("/notes", summary="新增 Markdown 笔记")
def save_note(body: Note, request: Request):
    title, text = prepare_note(body.text)
    library_id = target_library(request, body.library_id, body)
    with app.state.workspace.visible(request, library_id, actions=("upload",)) as catalog:
        return catalog.add(library_id, "note", title, text.encode(), text)


@resources.get("/documents/{doc_id}", summary="查看正文和版本号")
def document(doc_id: UUID, request: Request):
    with app.state.workspace.visible(request, doc_id=doc_id, actions=("search", "edit")) as catalog:
        doc, raw = catalog.source(str(doc_id))
    return {**public(doc), "text": decode_txt(raw)}


@resources.get("/documents/{doc_id}/download", summary="下载已保存的原文件")
def download(doc_id: UUID, request: Request):
    with app.state.workspace.visible(request, doc_id=doc_id) as catalog:
        doc, raw = catalog.source(str(doc_id))
    return Response(raw, media_type="application/octet-stream", headers={
        "Content-Disposition": "attachment; filename*=UTF-8''" + quote(doc["storage"], safe="")
    })


class Edit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    filename: str
    text: str
    library_id: str
    revision: str


@resources.put("/documents/{doc_id}", summary="编辑、改名或移动条目")
def update_document(doc_id: UUID, body: Edit, request: Request):
    with app.state.workspace.visible(request, body.library_id, doc_id, ("edit",)) as catalog:
        return catalog.edit(str(doc_id), body.filename, body.text, body.library_id, body.revision)


@resources.delete("/documents/{doc_id}", status_code=204, summary="删除条目及其源文件")
def delete(request: Request, doc_id: UUID, revision: str | None = None):
    with app.state.workspace.visible(request, doc_id=doc_id, actions=("delete",)) as catalog:
        catalog.delete(str(doc_id), revision)


class Message(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=12000)


class Query(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    question: str = Field(min_length=1, max_length=4000)
    library_id: str = "default"
    library_ids: list[str] | None = Field(default=None, min_length=1)
    document_ids: list[UUID] | None = Field(default=None, max_length=100)


class Chat(Query):
    language: Literal["zh", "en"] = "zh"
    provider: str = Field(default="deepseek", max_length=32)
    model: str | None = Field(default=None, max_length=160)
    endpoint_id: str | None = Field(default=None, max_length=64)
    history: list[Message] = Field(default_factory=list, max_length=12)


def retrieve(request: Request, body: Query, question: str):
    ids = None if body.document_ids is None else list(map(str, body.document_ids))
    library_id = target_library(request, body.library_id, body)
    workspace = app.state.workspace
    with workspace.catalog.lock:
        if isinstance(body, Chat) and ids == []:
            return []
        libs = list(dict.fromkeys(body.library_ids or [library_id]))
        user = auth.require_user(request)
        key = getattr(request.state, "developer_key", None)
        if ids is None and not key and not {"library_id", "library_ids"}.intersection(body.model_fields_set):
            libs = [lib for lib in workspace.catalog.libs if "search" in workspace.rights(user, lib)] or libs
        if not (key and key["shared"]):
            actions = {"search", "chat"} if isinstance(body, Chat) else {"search"}
            if any(not actions.intersection(workspace.rights(user, lib)) for lib in libs):
                raise HTTPException(403, "library_not_allowed")
        return workspace.catalog.search(question, ids, libs)


@resources.post("/search", summary="本地检索并返回引用片段")
def search(body: Query, request: Request):
    return retrieve(request, body, body.question)


def event(kind: str, **data):
    return json.dumps({"type": kind, **data}, ensure_ascii=False) + "\n"


async def chat_response(request: Request, body: Chat, authorization: str, send_stream: bool):
    settings = app.state.workspace
    settings.check_model(body.provider, body.model)
    options = resolve_chat(body.provider, body.model, authorization, MODEL, SERVER_KEY, body.endpoint_id,
                           settings.data.get("custom_base_url"))
    if options["api_key"].startswith("dw_"):
        raise HTTPException(400, "请勿将知识库访问密钥当作模型密钥。")
    question = body.question
    # Include the previous question for short, context-dependent follow-ups.
    if len(question) <= 10 or question.startswith(("那", "它", "他们", "其中", "这个", "还有", "继续", "上述")):
        previous = next((m.content for m in reversed(body.history) if m.role == "user"), "")
        if previous:
            question += "\n" + previous[:160]
    sources = await run_in_threadpool(retrieve, request, body, question)

    key = getattr(request.state, "developer_key", None)
    history = [m.model_dump() for m in body.history]
    meter = Meter(body.question, history, sources, body.language)
    ledger = app.state.usage
    ticket = await run_in_threadpool(ledger.begin, request.state.administrator["id"], "api" if key else "web",
                                     key, body.provider, options["model"], meter.prompt_tokens)
    # Avoid advertising a huge personal balance as a requested model context.
    maximum = ticket.max_tokens
    outbound_limit = None if not ticket.model_limit and maximum and maximum > 8192 else maximum
    success = False
    proxy = app.state.proxies.get(body.provider)

    async def answer():
        nonlocal success
        try:
            transport = (httpx.AsyncClient(proxy=proxy, trust_env=False, timeout=httpx.Timeout(120, connect=12))
                         if proxy else nullcontext(app.state.deepseek))
            async with transport as client:
                async for text in generate(
                    client, **options, question=body.question, language=body.language,
                    history=history, sources=sources, meter=meter if ticket.tracking else None,
                    max_tokens=outbound_limit, local_limit=maximum,
                ):
                    yield text
            success = True
        finally:
            with anyio.CancelScope(shield=True):
                await run_in_threadpool(ledger.finish, ticket, meter.prompt_tokens if meter.started else 0,
                                        meter.completion_tokens, meter.estimated, success)

    if not send_stream:
        try:
            return {"answer": "".join([text async for text in answer()]), "sources": sources}
        except DeepSeekError as exc:
            raise HTTPException(502, str(exc)) from exc

    async def stream():
        try:
            yield event("sources", sources=sources)
            async for text in answer():
                yield event("delta", text=text)
            yield event("done")
        except DeepSeekError as exc:
            yield event("error", message=str(exc))
        finally:
            # Also release a reservation on disconnect before the model iterator starts.
            if not success:
                with anyio.CancelScope(shield=True):
                    await run_in_threadpool(ledger.finish, ticket, meter.prompt_tokens if meter.started else 0,
                                            meter.completion_tokens, meter.estimated, False)

    return StreamingResponse(stream(), media_type="application/x-ndjson",
                             headers={"X-Accel-Buffering": "no"})


# The original UI sends the model credential in Authorization. Versioned integrations
# always authenticate with a BlueKatt-Rag key and pass model credentials separately.
WEB_PERMISSIONS = {
    health: (), libraries: (), create_library: ("libraries", "create_library"), rename_library: ("libraries",),
    remove_library: ("libraries",), reindex: ("libraries",), documents: ("search", "edit", "delete"),
    upload: ("upload",), save_note: ("upload",), document: ("search", "edit"), download: ("search",),
    update_document: ("edit",), delete: ("delete",), search: ("search",),
}


def web_access(request: Request):
    actor = auth.require_user(request)
    required = WEB_PERMISSIONS.get(request.scope["endpoint"])
    if required is None or (required and not set(required).intersection(actor["permissions"])):
        raise HTTPException(403, "permission_denied")


app.include_router(resources, prefix="/api", include_in_schema=False, dependencies=[Depends(web_access)])


@app.post("/api/chat", include_in_schema=False, dependencies=[Depends(auth.require_permission("chat"))])
async def chat(request: Request, body: Chat, authorization: str = Header(default="")):
    # Only the signed-in web session can use an account's stored model key.
    # Pass the very same endpoint ID to resolve_chat so a concurrent custom
    # address change cannot redirect a credential to the new destination.
    if not authorization:
        provider = app.state.workspace.providers.get(body.provider)
        if provider and provider["auth"] != "none" and body.endpoint_id in (None, provider["endpoint_id"]):
            if body.provider != "custom" or body.endpoint_id is not None:
                body.endpoint_id = provider["endpoint_id"]
                personal = await run_in_threadpool(model_keys.load_key, app.state.accounts,
                                                   auth.require_user(request)["id"], body.provider, body.endpoint_id)
                if personal:
                    authorization = "Bearer " + personal
    return await chat_response(request, body, authorization, True)


class ApiChat(Chat):
    stream: bool = Field(False, description="启用时以 NDJSON 返回 sources、delta、done 或 error")


@resources.post("/chat", summary="基于知识库问答，返回答案和引用", responses={
    200: {"content": {"application/x-ndjson": {"schema": {"type": "string"}}}},
})
async def api_chat(request: Request, body: ApiChat, x_model_key: str = Header(default="", description="模型服务的密钥，直接传值")):
    """默认返回 answer 和 sources。Ollama 无需密钥，服务端只为 DeepSeek 提供可选默认密钥。"""
    return await chat_response(request, body, "Bearer " + x_model_key if x_model_key else "", body.stream)


app.include_router(resources, prefix="/api/v1", dependencies=[Depends(require_key)], responses={
    401: {"description": "密钥无效或缺少调用模型所需的凭证"},
    403: {"description": "权限不足"},
})
