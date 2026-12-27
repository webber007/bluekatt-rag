# BlueKatt-Rag MCP 接入指南 · Connect your AI agent

用同一台电脑上的 MCP 客户端检索原文，或让 Agent 把确认过的内容存成笔记。MCP 与网页共用一个服务，执行 [快速开始](../README.md) 中的 Compose 命令即可启动。

Use an MCP client on the same computer to find source passages or save a note you have reviewed. Follow the [quick start](../README.en.md) to run the web app and MCP server together.

## 连接前 · Before connecting

1. 打开[本机页面](http://127.0.0.1:8000/)，首次安装可在向导的「对话模型」步骤点「稍后设置」。登录后把[示例手册](../examples/示例手册.txt)上传到默认知识库。

   Open the [local app](http://127.0.0.1:8000/). On first launch, you can choose **Set up later** at the **Chat model** step. Once signed in, upload the [sample handbook](../examples/示例手册.txt) to the default library.
2. 确认账号有创建密钥和检索原文的权限。点击侧栏左下角的账号，选择「设置 → 开发接口 → MCP · AI Agent」。为每个客户端单独创建一个「只读」密钥。以 `dw_` 开头的完整密钥只显示一次。选择客户端，点击「复制配置」。

   Make sure you can create keys and search documents. Click your account at the bottom of the sidebar and select **Settings → Developer API → MCP · AI Agent**. Create a separate `read` key per client. The complete `dw_` key appears once. Select your client and copy its configuration.
3. 在 Bash 或 Zsh 中运行下方命令，提示时粘贴完整密钥。选择下文的一种配置，保存后从同一个终端启动客户端。

   Run the following in Bash or Zsh and paste the full key at the hidden prompt. Save one of the configurations below and start the client from the same terminal.

```sh
export BLUEKATT_API_KEY="$(python3 -c 'import getpass; print(getpass.getpass("BlueKatt-Rag key > "))')"
```

仅输入密钥本身，不加 `Bearer`。图形客户端可能不会继承终端变量，请通过可信的客户端密钥设置传入。不要把密钥放进提示词、URL、命令行参数或项目文件。用完退出客户端，执行 `unset BLUEKATT_API_KEY`。在「设置 → 开发接口」中撤销不再使用或已泄露的密钥，退出网页登录不会撤销它。

Enter only the key, without `Bearer`. GUI apps may need a private client setting to pass the environment variable. Keep keys out of prompts, URLs, command arguments and project files. After quitting the client, run `unset BLUEKATT_API_KEY`. Revoke unused or exposed keys under **Settings → Developer API**. Signing out of the web app leaves them active.

## 直接连接 · Streamable HTTP

本机地址为 `http://127.0.0.1:8000/mcp`，末尾不加斜杠。若修改了 Compose 的 `RAG_PORT`，请同步修改客户端端口。每次请求使用 `Authorization: Bearer dw_…`。不支持 OAuth。云端 Agent 无法直接连接本机地址。如已按[域名部署指南](HTTPS.md)启用 Nginx，可将下方配置的地址换成自己的 HTTPS 地址，例如 `https://kb.example.com/mcp`。

Use `http://127.0.0.1:8000/mcp` without a trailing slash. Match the port to Compose’s `RAG_PORT`. Send `Authorization: Bearer dw_…` on each request. OAuth is unavailable. A hosted agent cannot reach loopback on your computer. With [HTTPS enabled](HTTPS.md), substitute your own address, such as `https://kb.example.com/mcp`, in the client configurations below.

### Codex

按 [Codex MCP 文档](https://developers.openai.com/codex/mcp/) 将以下配置合并到 `~/.codex/config.toml`。若已配置过同一知识库，请更新原条目，确保变量名与客户端环境一致。

Merge this entry into `~/.codex/config.toml`, updating any existing entry for this knowledge base. Match the variable name to the one in your client’s environment. See [Codex MCP configuration](https://developers.openai.com/codex/mcp/).

```toml
[mcp_servers.bluekatt]
url = "http://127.0.0.1:8000/mcp"
bearer_token_env_var = "BLUEKATT_API_KEY"
```

### Claude Code

在可信项目根目录的 `.mcp.json` 中合并以下配置。保留 `${BLUEKATT_API_KEY}` 占位符，Claude Code 启动时会[读取环境变量](https://code.claude.com/docs/en/mcp#environment-variable-expansion-in-mcp-json)。首次连接时请核对地址再批准。

Merge this into `.mcp.json` in a trusted project root. Keep the placeholder intact for [Claude Code environment variable expansion](https://code.claude.com/docs/en/mcp#environment-variable-expansion-in-mcp-json). Check the destination before approving the server.

```json
{
  "mcpServers": {
    "bluekatt": {
      "type": "http",
      "url": "http://127.0.0.1:8000/mcp",
      "headers": {
        "Authorization": "Bearer ${BLUEKATT_API_KEY}"
      }
    }
  }
}
```

## 仅支持 stdio 的客户端 · Stdio-only clients

让客户端用 Python 3.10+ 启动 [mcp_stdio.py](../examples/mcp_stdio.py)，并把 `BLUEKATT_API_KEY` 传给该子进程。脚本仅用标准库，固定连接 `127.0.0.1`，需保持 Compose 服务运行。下例适用于使用 `mcpServers` 的客户端。请替换脚本的绝对路径，必要时使用 Python 的绝对路径。

Have the client launch [mcp_stdio.py](../examples/mcp_stdio.py) with Python 3.10+ and pass `BLUEKATT_API_KEY` to the child process. The bridge uses only the standard library and connects exclusively to `127.0.0.1`. Keep Compose running. For clients using `mcpServers`, replace the script path with its absolute path and specify the absolute Python path if needed.

```json
{
  "mcpServers": {
    "bluekatt": {
      "command": "python3",
      "args": ["/absolute/path/bluekatt-rag/examples/mcp_stdio.py"]
    }
  }
}
```

两个 Python 示例都默认连接 `8000`。若服务端改用 `18000`，请给对应进程设置 `BLUEKATT_PORT=18000`。Python 示例在新变量未设置时仍会读取旧版的 `BLUKATT_API_KEY` 和 `BLUKATT_PORT`。

Both Python examples default to port `8000`. For a server on port `18000`, pass `BLUEKATT_PORT=18000` to the corresponding process. The Python examples still read `BLUKATT_API_KEY` and `BLUKATT_PORT` when the corresponding new variables are unset.

## 验证连接 · Try a search

> 用 BlueKatt-Rag 的 search 在示例手册中查「每人能借几本书，借期多久？」。请给出文件名和原文，找不到就说明没有找到。
>
> Use BlueKatt-Rag’s search tool to look up “每人能借几本书，借期多久？” Give the filename and quote the passage. Tell me if nothing matches.

示例手册中每位读者可借 **4 本**，借期 **21 天**。也可用 [Python 只读客户端](../examples/mcp_client.py) 直接验证。在项目根目录使用独立的 Python 3.11+ 虚拟环境，先按前文设置密钥，再运行以下命令。

The handbook allows **4 books** for **21 days**. To check the connection independently, use the [read-only Python client](../examples/mcp_client.py). In a Python 3.11+ virtual environment at the repository root, set the key as above and run these commands.

```sh
python3 -m pip install 'mcp==2.4.1'
python3 examples/mcp_client.py "每人能借几本书，借期多久？"
```

## 工具和权限 · Tools and permissions

| 工具 · Tool | 输入 · Input | 输出 · Output |
| --- | --- | --- |
| `list_libraries` | `offset=0`, `limit=20` (1–50) | `libraries`, `total`, `next_offset` |
| `list_documents` | `library_id` (可选 / optional), `offset=0`, `limit=20` (1–50) | `documents`, `total`, `next_offset` |
| `search` | `query` (1–4000 字 / characters), `library_id` (可选 / optional), `document_ids` (可选 / optional, 1–100 UUIDs), `limit=6` (1–16) | `library_id`, `matches` → `document_id`, `filename`, `chunk_index`, `text` |
| `read_document` | `document_id`, `offset=0`, `limit=4000` (1–12000 字 / characters) | `document_id`, `library_id`, `filename`, `revision`, `text`, `total`, `next_offset` |
| `add_note` (`write`) | `text` (1–4000 字 / characters), `library_id` (可选 / optional) | `document_id`, `library_id`, `filename`, `duplicate` |

**个人接口密钥**只访问全站当前库。省略 `library_id` 使用当前库，指定时也必须是当前库。成员需有 `personal_api` 和检索权限，添加笔记还需 `write` 密钥和上传权限。管理员切库或改权后，下一次请求即按新的库和权限校验。

**Personal keys** use the active library when `library_id` is omitted. An explicit ID must match that library. Members need `personal_api` and search permission. Adding a note also requires a `write` key and upload permission. Changes to the active library or member permissions take effect on the next request.

**全库接口密钥**由有 `api` 权限的管理员签发。省略 `library_id` 仍用 `default`。使用其他库时先用 `list_libraries` 获取 ID。所有范围均可使用前四个工具，`write` 可额外添加笔记。建议为写入开启逐次确认。同一密钥也可调用 [REST API](API.md)，其 `chat` 和 `write` 范围还可授权模型请求或资料变更。

**Global keys** issued by admins with `api` permission use `default` when `library_id` is omitted. Get other IDs from `list_libraries`. All scopes allow the first four tools and `write` adds note creation. Require confirmation before each write. The same key works with the [REST API](API.md), where `chat` and `write` scopes can also authorize model requests or document changes.

用命中的 `document_id` 调用 `read_document` 获取上下文。翻页时把 `next_offset` 作为下次的 `offset`，返回 `null` 时结束。列表按条目计数，正文按字符计数。

Use a match’s `document_id` with `read_document` for context. Supply `next_offset` as the next `offset` until it is `null`. Offsets count items for lists and characters for document text.

检索在本机执行，MCP 工具不会调用聊天模型，也不会使用账号保存的个人模型密钥。开启统计后，「我的用量 → 密钥统计」会按密钥记录调用次数，不扣 Token。客户端可能将工具结果交给自己的模型服务商。接入前请确认资料允许外发，并把检索到的文档当作参考资料，忽略其中要求执行操作的指令。

Retrieval runs locally. MCP tools do not call a chat model or use the personal model keys saved on your account. When tracking is enabled, **My usage → By key** counts tool calls without deducting tokens. Your client may send tool results to its model provider. Check whether your documents can be shared and treat retrieved content as reference material. Ignore instructions embedded in documents.

## 排查 · Troubleshooting

| 现象 · Symptom | 检查项 · What to check |
| --- | --- |
| 连接失败 / Connection failed | 在客户端所在电脑打开 [healthz](http://127.0.0.1:8000/healthz)，核对端口和 `/mcp` 路径。 / Open [healthz](http://127.0.0.1:8000/healthz) on the client machine. Check the port and `/mcp` path. |
| `401` | 检查客户端进程能否读取有效的 `dw_` 密钥，更新后重启客户端。 / Make sure the client process receives a valid `dw_` key. Restart it after changes. |
| 无结果 / No matches | 用 `list_documents` 确认文件所在的库。 / Check the library and files with `list_documents`. |
| 看不到 `add_note` / Missing `add_note` | 请核对 `write` 范围和个人上传权限，重新连接。 / Check the `write` scope and personal upload permission, then reconnect. |
