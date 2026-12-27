"""English Swagger view of the same public API. Never mutate FastAPI's cached schema."""

from fastapi import FastAPI
from fastapi.openapi.docs import get_swagger_ui_html

_TEXT = {
    "运行状态和可用模型": "Check service status and available models",
    "列出知识库": "List libraries",
    "新建知识库": "Create a library",
    "重命名知识库": "Rename a library",
    "删除空知识库": "Delete an empty library",
    "从本机文件重建全部索引": "Rebuild all indexes from local files",
    "列出库内文档和笔记": "List documents and notes in a library",
    "上传 TXT 或 Markdown 文件": "Upload a TXT or Markdown file",
    "新增 Markdown 笔记": "Save a Markdown note",
    "查看正文和版本号": "Read an item and its revision",
    "编辑、改名或移动条目": "Edit, rename or move an item",
    "删除条目及其源文件": "Delete an item and its source file",
    "下载已保存的原文件": "Download the saved source file",
    "本地检索并返回引用片段": "Search locally and return matching passages",
    "基于知识库问答，返回答案和引用": "Ask a question and return an answer with sources",
    "默认返回 answer 和 sources。Ollama 无需密钥，服务端只为 DeepSeek 提供可选默认密钥。":
        "Returns answer and sources by default. Set language to en for English. Ollama does not "
        "require a key. Only DeepSeek can use the optional server key.",
    "启用时以 NDJSON 返回 sources、delta、done 或 error": "Stream sources, delta, done or error as NDJSON",
    "知识正文，最多 4000 字": "Note text, up to 4,000 characters",
    "TXT 或 Markdown 文档（.txt、.md、.markdown），最大 5 MB": "TXT or Markdown (.txt, .md, .markdown), up to 5 MB",
    "在本机页面「开发接口」生成 dw_ 开头的访问密钥。": "Generate a dw_ key in Developer API in the local app.",
    "模型服务的密钥，直接传值": "Model provider key without a prefix",
    "密钥无效或缺少调用模型所需的凭证": "Invalid key or missing model credentials",
    "权限不足": "Insufficient permissions",
}


def _translate(node):
    if isinstance(node, dict):
        return {key: _translate(value) for key, value in node.items()}
    if isinstance(node, list):
        return [_translate(value) for value in node]
    return _TEXT.get(node, node) if isinstance(node, str) else node


def add_english_docs(app: FastAPI):
    @app.get("/openapi.en.json", include_in_schema=False)
    def english_schema():
        schema = _translate(app.openapi())
        schema["info"].update(
            title="BlueKatt-Rag API",
            description="Create a key in Settings → Developer API. Select Authorize and paste "
                        "the dw_ key. Personal keys can access the published library within the account's "
                        "permissions. Shared keys apply to every library within their scope. Use X-Model-Key "
                        "for a separate model provider key.",
        )
        return schema

    @app.get("/docs/en", include_in_schema=False)
    def english_docs():
        return get_swagger_ui_html(openapi_url="/openapi.en.json", title="BlueKatt-Rag API")
