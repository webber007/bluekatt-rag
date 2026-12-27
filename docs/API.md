# 大蓝猫知识库 · BlueKatt-Rag 开发接口

本机默认地址为 `http://127.0.0.1:8000/api/v1`。可查阅 [中文接口文档](http://127.0.0.1:8000/docs)、[English API docs](http://127.0.0.1:8000/docs/en) 或 [OpenAPI JSON](http://127.0.0.1:8000/openapi.json)。下文的路径均相对于 `/api/v1`。

> 网页和旧版资料接口使用登录账号的权限。程序调用 `/api/v1` 需要独立的接口密钥。保留 API 的本机绑定。如已按[域名部署指南](HTTPS.md)启用 Nginx，请将下文的服务地址替换为自己的 HTTPS 地址，例如 `https://kb.example.com/api/v1`。

需要接入 Codex、Claude Code 等 AI Agent 时，请看 [MCP 接入指南](MCP.md)。MCP 使用独立路径 `/mcp`，与 REST 共用开发接口密钥。REST 的操作范围更广，请按客户端的实际需要分别创建密钥。

## 第一次检索

1. 按 [README](../README.md) 启动服务，首次使用时按向导创建主管理员。只检索文档可在模型步骤点「稍后设置」。进入默认知识库后上传[示例手册](../examples/示例手册.txt)。
2. 使用有权创建密钥且能检索原文的账号登录[本机页面](http://127.0.0.1:8000/)。点击侧栏左下角的账号，选择「设置 → 开发接口」，创建一个 `read` 密钥。完整密钥以 `dw_` 开头，只显示一次。仅在客户端保存，丢失或泄露时在原页面撤销并新建。密钥管理不对 v1 客户端开放。
3. 在项目根目录打开 Bash 或 Zsh，执行以下命令。提示时粘贴密钥，输入不会回显。

```sh
export BLUEKATT_API_KEY="$(python3 -c 'import getpass; print(getpass.getpass("大蓝猫知识库接口密钥 > "))')"
python3 examples/client.py "每位读者能借几本书，借期多久？"
```

[Python 示例](../examples/client.py) 只使用标准库。它会打印来源文件名、片段编号和原文。示例手册中的借阅上限是 4 本，借期为 21 天。指定其他库或端口可加 `--library 库ID` 和 `--port 8000`。输出可能包含私人资料，请谨慎保存日志。

升级后原有 `dw_` 密钥仍然有效。Python 示例依次检查 `BLUEKATT_API_KEY`、`BLUKATT_API_KEY`、`DAMIAO_API_KEY` 和 `DAWANG_API_KEY`，使用第一个已设置的变量。下方的 shell 示例统一使用新变量。

## 权限和认证

每次请求都要携带 `Authorization: Bearer dw_…`，包括 `GET /health`。退出网页版不会撤销密钥。每次调用都会检查所属账号及其权限，改权立即生效，移除账号后相应密钥失效。更新密钥后重新执行上面的 `export` 命令。

- **个人接口密钥**由具备 `personal_api` 权限的成员创建。`GET /libraries` 只返回全站当前库。可选的 `library_id` 省略时使用当前库，显式指定时必须与当前库相同。管理员切库后，下次调用即按新库校验。操作必须同时符合密钥范围和账号权限，例如持有 `write` 密钥的成员仍需删除权限才能删除文档。
- **全库接口密钥**由有 `api` 权限的管理员创建。`GET /libraries` 返回全部库，省略 `library_id` 时使用 `default`。旧版无归属密钥升级为主管理员的全库密钥。
- 可从 `GET /health` 的 `active_library` 确认全站当前库。仅全库 `write` 密钥可以管理知识库、跨库移动文档和重建索引。

| 创建时选择 | 该范围最多允许的操作 |
| --- | --- |
| `read` | 查看服务状态、列出知识库和文档、读取或下载原文、检索 |
| `chat` | 包含 `read` 权限，另可调用模型问答，可能产生费用 |
| `write` | 包含 `chat` 权限，另可创建、编辑、移动和删除资料，以及重建索引 |

以下示例在同一个终端运行。这个函数从环境变量读取密钥，通过标准输入传给 curl。若修改过端口，请同步调整 `BASE`。

```sh
BASE=http://127.0.0.1:8000/api/v1
bluekatt_api() {
  printf 'Authorization: Bearer %s\n' "$BLUEKATT_API_KEY" |
    curl --noproxy '*' -sS -H @- "$@"
}

bluekatt_api "$BASE/health"
bluekatt_api "$BASE/libraries"
bluekatt_api "$BASE/documents"
bluekatt_api "$BASE/search" -H 'Content-Type: application/json' \
  -d '{"question":"借期多久？"}'
```

`POST /search` 返回 JSON 数组，每项包含 `document_id`、`filename`、`chunk_index` 和 `text`。检索不调用聊天模型。空数组表示没有命中。

检索与问答都接受以下字段。

| 字段 | 用法 |
| --- | --- |
| `question` | 必填，最多 4000 字 |
| `library_id` | 可选，个人密钥默认当前库，全库密钥默认 `default`。指定时使用 `GET /libraries` 返回的 `id`，不要传显示名称 |
| `document_ids` | 省略时检索所选库。可传该库最多 100 个文档 UUID。传 `[]` 跳过检索，可用于直接对话 |

## 模型问答

使用 `chat` 或 `write` 密钥，个人密钥还需账号具备问答权限。向导或「设置 → 模型设置 → 个人密钥」保存的个人模型密钥跟随账号，仅供登录后的网页问答使用。REST 不会自动使用它。向导选定模型后，初始 `allowed_models` 清单中只有该模型。以下示例假定默认 DeepSeek 模型仍在可用清单中，且已设置仅供 DeepSeek 使用的 `DEEPSEEK_API_KEY`。调用云端模型会将问题、提交的历史和命中的片段发送给对应服务商。

```sh
bluekatt_api "$BASE/chat" -H 'Content-Type: application/json' \
  -d '{"question":"每人最多借几本书？","stream":false}'
```

- `POST /chat` 接受 `"language":"zh"`（默认，中文）或 `"language":"en"`（英文）来指定回答语言。客户端可独立选择语言，网页切换语言不会改变外部调用的默认值。
- 默认返回 `{"answer":"…","sources":[…]}`。传 `"stream":true` 时可加 `curl` 的 `-N` 选项，按行解析 JSON。读取首个 `sources` 事件，将每个 `delta` 事件的 `text` 拼接起来，收到 `done` 表示完成。遇到 `error` 时读取 `message`，即使 HTTP 状态为 200 也要处理。
- 先从 `GET /health` 的 `allowed_models` 选择一组 `provider` 和 `model`，将两个字段一并传给 `POST /chat`。省略 `model` 时使用该服务的默认模型，也须在清单内。管理员在「设置 → 模型设置 → 可用模型」维护清单，网页和 REST 请求都会校验。返回 403 `model_not_allowed` 时请刷新清单并重新选择。
- `GET /health` 的 `providers` 包含各服务信息。调用 `custom` 前请核对 `providers.custom.origin` 与管理员配置的服务一致，并在请求中传入 `providers.custom.endpoint_id` 的值作为 `endpoint_id`。全部自定义模型共享一个地址，地址变动后需重新核对。聊天请求中不能指定任意地址。
- 如果本次请求需要提供模型密钥，用独立请求头 `X-Model-Key: 模型密钥` 传入原值。继续保留知识库接口的 `Authorization` 请求头。不要把任一种密钥写进 URL、请求正文或源码。
- 多轮对话由调用方传入 `history` 数组，最多 12 条。每项包含 `role`（`user` 或 `assistant`）和 `content`，每条最多 12000 字。

例如，单次传入自己的 DeepSeek 模型密钥并接收流式结果。

```sh
MODEL_KEY="$(python3 -c 'import getpass; print(getpass.getpass("DeepSeek 模型密钥 > "))')"
printf 'Authorization: Bearer %s\nX-Model-Key: %s\n' "$BLUEKATT_API_KEY" "$MODEL_KEY" |
  curl --noproxy '*' -sS -N -H @- -H 'Content-Type: application/json' "$BASE/chat" \
    -d '{"provider":"deepseek","question":"可以续借吗？","stream":true}'
unset MODEL_KEY
```

### 用量、额度和代理

开启统计后，可在「设置 → 我的用量 → 密钥统计」按密钥查看 REST、MCP 调用次数与 Token 总量。非模型操作只计次数。限量独立于统计，网页和本账号所有密钥的问答共用余额。按输入和输出 Token 结算，缺少服务商数据时采用估算值，断流也可能扣减已产生的用量。

开启限量后，请求会预留预计输入量和可能的输出量。未设置模型单次输出上限时，可能暂时预留全部可用余额。同一账号并发请求收到 429 `quota_exhausted` 时，先等其他问答结束，再检查余额。管理员可在「用量管理」调整额度或设置每个模型的输出上限。启用「模型代理」后，对应服务的 REST 问答也通过该出站代理发送。

## 写入和维护

以下两条命令会修改 `default`，请仅在测试实例使用 `write` 密钥执行。个人密钥还需上传权限，且当前库必须是 `default`。写入结果含 `id` 和 `revision`。同库内容重复时返回 `duplicate: true`。

```sh
bluekatt_api "$BASE/notes" -H 'Content-Type: application/json' \
  -d '{"library_id":"default","text":"图书室每周一闭馆。"}'
bluekatt_api "$BASE/documents?library_id=default" -F 'file=@examples/示例手册.txt'
```

| 方法和相对路径 | 说明 |
| --- | --- |
| `POST /notes` | 传笔记正文 `text`，最多 4000 字，无需加「记住」指令 |
| `POST /documents?library_id=default` | 使用 multipart 表单字段 `file`，支持 .txt、.md 和 .markdown，单个文件最大 5 MB |
| `GET /documents/{id}` | 读取元数据、`text` 和当前 `revision` |
| `GET /documents/{id}/download` | 下载源文件，响应为二进制内容 |
| `PUT /documents/{id}` | JSON 同时传 `filename`、`text`、`library_id` 和 `revision`。文件名保留受支持的扩展名，笔记可直接用标题。改变 `library_id` 即移动 |
| `DELETE /documents/{id}?revision={revision}` | 以刚读取的版本删除源文件和索引，成功返回 204 |
| `POST /libraries`、`PUT /libraries/{id}` | JSON 传 `{"name":"测试库"}` 新建或重命名 |
| `DELETE /libraries/{id}` | 只能删除非默认且未在网页中启用的空库。当前库需先由管理员在「设置 → 知识库设置」切换 |
| `POST /reindex` | 扫描所有库的磁盘文件并重建索引，无需正文 |

## 常见错误

先查看 HTTP 状态和响应中的 `detail`。401 时检查接口密钥，若仅问答失败也要检查模型密钥。403 时检查密钥范围、账号权限（`permission_denied`）、当前库（`library_not_allowed`）和可用模型（`model_not_allowed`）。跨站请求也可能被拒绝。404 时检查库与文档 ID。409 表示状态冲突，请重新读取并核对最新版本再决定是否重试。413 表示请求过大，400 或 422 时检查参数和正文格式。502 时检查模型服务和模型密钥，503 时检查 Qdrant 服务。

调用结束后可执行 `unset BLUEKATT_API_KEY` 清除当前终端中的变量。如需让密钥失效，在「开发接口」撤销。
