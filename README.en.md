# BlueKatt-Rag

**v0.4.2** · [简体中文](README.md) · [Quick start](#quick-start) · [How it works](#how-it-works) · [REST API](docs/API.md) · [MCP](docs/MCP.md) · [Contributing](CONTRIBUTING.md) · [Apache-2.0](LICENSE)

BlueKatt-Rag is a self-hosted knowledge base for text files, Markdown and notes. Search your documents locally, ask questions in English or Chinese, and follow an answer’s citations back to the original passages. Your own applications and AI agents can search the same library through REST and MCP.

> My blue British Shorthair waits for me to come home every day. I named BlueKatt-Rag after my cat.
>
> — [webber007](https://github.com/webber007)

![BlueKatt-Rag chat interface](docs/preview.en.jpg)

## Quick start

Install Git and Docker with Compose v2. **You can upload, index and search documents without a chat model or API key.** The first build and model download need internet access.

```sh
git clone https://github.com/webber007/bluekatt-rag.git
cd bluekatt-rag
docker compose up -d --build --wait
```

If you downloaded a source archive, extract it and run just the Compose command in the directory containing `compose.yaml`.

Open [BlueKatt-Rag](http://127.0.0.1:8000/). The default deployment is accessible only on this computer. The API downloads and verifies the embedding model in the background. Keyword search works while it loads.

### First launch

The [setup wizard](docs/setup.en.jpg) opens if you haven't created an administrator yet. Deployments with an existing administrator go directly to sign-in.

1. Under **Appearance**, select **English** or **简体中文** as the site default. Choose the name and logo for the sign-in page and sidebar, or keep the defaults.
2. At the **Owner** step, create the first administrator with a username and password. The owner has all permissions. There are no default credentials.
3. Under **Chat model**, select a provider and confirm the model ID, such as DeepSeek’s `deepseek-v4-flash`. **Finish setup** makes this the only model available to web and REST chat. If you enter a personal API key, the wizard creates the owner account and signs you in first. It then sends the key in a separate authenticated request. The server encrypts it and saves it for your account. **Set up later** keeps the original default model list and lets you upload and search documents right away.

### Try document search and chat

1. **Upload a file.** Click your account at the bottom of the sidebar and select **Settings → Libraries**. Click **Upload TXT or Markdown** to choose the [sample handbook](examples/示例手册.txt), or drag it into the upload box. Close Settings, enter `借阅与续借` in the chat box and select **Search**. The Chinese handbook says readers may borrow four books for 21 days. You can upload `.txt`, `.md` and `.markdown` files up to 5 MB each, encoded as UTF-8, GBK, GB18030 or UTF-16 with a BOM.
2. **Save a note.** Type `Remember: The reading group meets at 3 pm.` and press Enter. You can also use **Save note** to save up to 4,000 characters as Markdown. Search for `reading group` to check that the note was indexed.
3. **Ask a question.** Choose a model beside Send. Add a provider key under **Settings → Models → Personal keys** if needed. Ask “How many books can I borrow and for how long?” and press Enter. Select a citation number to check the source. Shift + Enter inserts a line break.

Type `Change: 3 pm to 4 pm` to preview a replacement when the selected entry contains a single exact match. Use `Forget: reading group` to review candidates for deletion. Both actions require explicit confirmation. Deletion removes the entire selected item.

## How it works

BlueKatt-Rag uses retrieval-augmented generation (RAG). It finds relevant passages locally before asking your selected model to answer.

| Stage | Implementation |
| --- | --- |
| Web app and API | FastAPI and Uvicorn on Python 3.12 serve a bilingual HTML, CSS and JavaScript interface, the REST API and the MCP endpoint. |
| Ingestion | Uploads and notes stay on disk. The app splits text into overlapping passages of up to 420 characters, preferring paragraph and sentence boundaries. It indexes keywords immediately. |
| Embeddings | [BGE-small-zh-v1.5](https://huggingface.co/Xenova/bge-small-zh-v1.5) runs locally on the CPU through ONNX Runtime. It produces 512-dimensional vectors in the background. The model is tuned for Chinese. |
| Retrieval | Qdrant combines keyword matches and semantic similarity with reciprocal rank fusion. Ordinary searches return up to six ranked passages. Document summaries sample passages across the text. |
| Answers | The selected model receives your question, recent conversation and retrieved passages with filenames. The web app streams the answer and lets you inspect the numbered sources. |
| Storage | SQLite stores accounts, permissions, encrypted personal model keys, developer key digests and usage. Docker volumes hold the Qdrant index and model cache. |

**Privacy** depends on your model choice. Local search and note creation never call a chat provider. For chat, a remote provider receives the question, up to six recent turns and the selected source material. Use a local model such as Ollama if these must stay on your machine.

## Deployment and upgrades

For a local deployment, run these commands in the project directory as needed.

| Task | Command |
| --- | --- |
| Check container health | `docker compose ps` |
| Inspect startup or model download errors | `docker compose logs --tail=100 api` |
| Stop the local services | `docker compose stop` |
| Restart stopped services | `docker compose start` |

To change the local port, set `RAG_PORT` in `.env` and run `docker compose up -d --wait`. Run one API process per data directory. For independent installations, use a different directory, `RAG_PORT` and `COMPOSE_PROJECT_NAME` for each. The default project name is `rag` to preserve existing volumes.

### Optional domain and HTTPS

Point your domain at the server and make TCP ports 80 and 443 available. With Python 3.10 or later, run the installer from the project directory.

```sh
python3 scripts/install.py
```

Choose Nginx, enter the hostname and either supply a PEM certificate and private key or use Certbot for automatic issuance and renewal. Keep the API bound to loopback and Qdrant on the internal Docker network. The [HTTPS guide](docs/HTTPS.md) covers DNS, certificates and noninteractive setup.

Create the owner locally or enter the private `BLUEKATT_SETUP_TOKEN` from the server’s `.deploy/setup.env` in the first-run wizard over HTTPS. Review permissions, registration and quotas before opening access.

### Upgrades

**Before upgrading**, back up the entire `data/` directory as described below. Replace the application files and rerun the original startup or installer command. Existing administrators retain full access. Review their permissions under **Settings → Members & roles**. If you roll back, restore the pre-upgrade account and developer key databases too. Older releases may treat ordinary members as administrators and personal keys as global keys.

## Give an AI agent access to your library

Codex, Claude Code and other MCP clients on the same computer can search and read documents without a chat model configured in BlueKatt-Rag. If you can create keys, click your account at the bottom of the sidebar and select **Settings → Developer API → MCP · AI Agent**. Create a separate `read` key for each client. Set `BLUEKATT_API_KEY` in the client's environment. Copy the configuration and restart the client. The default Streamable HTTP endpoint is `http://127.0.0.1:8000/mcp`.

Try asking “Use BlueKatt-Rag to find when the reading group meets. Quote the note and give its filename.” Personal keys require search permission. Adding notes also needs a `write` key and upload access. Your agent may send results to its model provider. See the [MCP setup guide](docs/MCP.md) for configuration, stdio support and examples.

## Settings and members

Click your avatar or username at the bottom of the sidebar. The menu opens above your account and shows your role. Select **Settings** or **Sign out**. In Settings, the left pane lists the pages you can access. Select a page to edit its options on the right.

| Page | What you can do |
| --- | --- |
| Appearance | Authorized admins can change the site name, logo and default language. **Show footer attribution** is on by default. Turn it off and save to hide “Powered by BlueKatt-Rag” and the GitHub icon sitewide. A personal language choice here or at sign-in takes priority in this browser. Use up to 48 characters or leave the title blank to reset it. JPG, PNG and WebP images up to 2 MB are cropped to a square. |
| My account | View your role and change your password. Sessions last seven days. Changing your password ends your other sessions. |
| My usage | View your balance, daily activity, per-key totals and call log. |
| Models | Save personal keys. Authorized admins can also manage the allowed models. |
| Model proxy | Configure an outbound proxy for each chat provider. |
| Libraries | Upload and manage documents in the active library as permissions allow. Authorized admins can also create, switch or rename libraries, delete empty ones and rebuild the index. |
| Members & roles | Review requests, add members or administrators, update permissions and remove accounts. |
| Sign-up & email | Choose a registration method, configure SMTP and test delivery. |
| Usage controls | Configure defaults, grant credits, adjust balances and set model output limits. |
| Developer API | Create or revoke keys shared by REST and MCP. |
| Help | Check usage instructions and service status. |

### Registration

Usernames accept 2–32 Unicode letters, digits, dots, underscores or hyphens and are unique regardless of case. Passwords accept 10–128 characters with at least one non-whitespace character. Self-registration also requires a unique email address. Sign in with your username and password.

- **Administrator approval** is the default. Select **Create a member account** on the sign-in screen. This mode checks the email format and works without SMTP. A reviewer opens **Members & roles → Pending approval**, checks the applicant's identity and selects permissions before approving or declining. Pending users cannot sign in.
- **Open sign-up with email verification** requires a working SMTP host and port reachable from Docker. Under **Sign-up & email**, enter the sender address, SSL/TLS or STARTTLS and any required SMTP credentials. **Send test email** sends a real message. Check the recipient and settings before confirming. The test leaves settings unchanged. Select open sign-up and save. Members enter their registered email, password and six-digit code to activate their account. New members can then sign in, chat, search and create personal developer keys.
- Codes expire after 10 minutes. Wait 60 seconds to resend. After five wrong entries, request a fresh code. Use **I have a code** to resume verification. Changing the registration method invalidates unfinished email verifications. Existing approval requests still need review.

### Permissions

**Add member** creates an active account without email verification. Grant chat with citations, source search and downloads, uploads and notes, editing, deletion and personal developer keys (`personal_api`) independently. Administrators can also manage libraries, allowed models and proxies, branding, members and email, global keys (`api`), or usage and quotas (`usage`) when granted those permissions. **Chat itself can return source passages.** Only grant it to people allowed to see that material.

The owner retains all permissions. Reviewers can only grant their own permissions. They cannot change the owner, themselves or members with permissions beyond theirs. Permission changes and account removal invalidate the affected user's sessions. On shared devices, use separate browser profiles and sign out when finished to protect your local chats and account access.

### Usage and quotas

- **My usage** shows daily input and output tokens by UTC date, REST and MCP call counts and token totals by key, and a log in the browser’s local time zone. Estimates appear with `≈` when the provider omits token counts. REST and MCP operations without model calls count as calls with zero tokens.
- **Usage controls → Defaults** starts with tracking and quotas off and 100,000 tokens per new account. The two switches work independently. Turning off tracking preserves history and stops new logs. Quotas still deduct tokens when enabled. Tracking alone leaves balances intact. Applying defaults to existing members updates only the switches.
- Under **Members**, adjust individual settings and balances or grant tokens to several accounts at once. Quotas also apply to administrators. Web chat and REST chat with any of your keys share your balance. Requests reserve credit and settle input and output tokens when finished. Interrupted calls may still incur charges. Insufficient credit returns HTTP 429.
- Under **Models**, set a per-response output limit for each provider and model pair. With that switch off, only account quotas and provider limits apply.

## Manage knowledge

Only authorized administrators can change the active library in **Settings → Libraries**. Everyone's new chats and uploads use this library. Opening a conversation from another or deleted library shows a read-only history and leaves the active library unchanged. To delete a library it must be empty, inactive and different from the default.

In **Settings → Libraries**, inspect, download and edit documents as permissions allow. In chat, use the selector below the input to search all documents or a single file, or skip retrieval. Moving documents between libraries also requires library management access. Moving or renaming preserves the saved bytes. Editing the body replaces the saved content with UTF-8 text. Deleting an entry removes the current source and index. Saved conversations retain citation snapshots.

| Location | Contents |
| --- | --- |
| `data/knowledge/<library>/` | Uploaded source files |
| `data/notes/<library>/` | Markdown notes |
| `data/config/catalog.json` | Stable IDs, titles and file revisions |
| `data/config/workspace.json` | Site title, image, footer visibility, default language, active library, custom endpoint and allowed models |
| `data/config/mail.json` | Sign-up method and SMTP credentials |
| `data/config/model-proxy.json` | Outbound proxy settings and credentials by provider |
| `data/config/auth.sqlite3` | Accounts, emails, permissions, password and verification code hashes, sessions, balances, usage and encrypted personal model keys |
| `data/config/model-keys.key` | Master key for personal model keys |
| `data/config/access.sqlite3` | Developer key digests, owners and scopes |
| `data/backups/` | Legacy migration data, when present |
| Docker volumes | Qdrant index and embedding model cache |
| Browser profile | Last 30 conversations, citation snapshots, model preferences and any unmigrated legacy keys |

The server encrypts personal model keys with AES-256-GCM. Restore `data/config/auth.sqlite3` and `data/config/model-keys.key` as a pair. A host administrator with access to both files can decrypt the keys. Restrict file access and encrypt full backups.

SMTP and model proxy passwords are stored in plaintext in their respective configuration files with mode `0600`. Protect these files and backups. For HTTPS deployments, keep the private keys and credentials in `.deploy/` secure too. Keep all of them out of Git. Site images and titles are visible before sign-in.

After external file edits, select **Settings → Libraries → Rebuild index**. The API also checks files on startup. Each library contains a single level of files. Hidden files, nested folders and symbolic links are skipped. Use the UI for moves and renames to preserve IDs.

To back up, stop writes with `docker compose stop api`, copy the entire `data/` directory to a private location, back up your optional `.env` separately and run `docker compose start api`. Restore into a clean deployment before starting it. Review administrators, personal model keys and developer keys after restoring. Accounts, keys and permissions revert to their state at backup time. The backup excludes local chats and unmigrated browser keys.

On the first upgrade without source directories, the app attempts to recover normalized text from the original `txt_bge_v1` collection. Review recovered content because the original bytes were never saved. The previous collection is retained. The current index continues to use `dawang_v1` for compatibility.

## Model services and privacy

**Personal model keys.** In **Settings → Models → Personal keys**, enter a provider key and select **Save and use**. The server stores keys separately by account, provider and endpoint. Sign in to the same account on the same deployment from another browser to use the key. The app never displays the full saved key. Signing out keeps it. **Clear key** removes the key for the selected provider and endpoint on your account. Deleting the account removes all of its personal model keys.

**Migrate a browser key.** A legacy key still works in the original browser at the original site address. To use it across browsers, sign in there, open **Personal keys**, select the provider and click **Save and use** again to confirm migration.

In **Settings → Models → Allowed models**, choose DeepSeek, OpenAI, Qwen (Beijing), SiliconFlow, Ollama or a custom service. Enter a model ID supported by that provider and click **Add model**. The allowed provider and model pairs apply to both web chat and REST chat. Adding a model does not install it or share your personal key.

For a custom OpenAI-compatible streaming Chat Completions service, enter its base URL such as `https://api.example.com/v1` and model ID directly in the form. No `.env` edit is necessary. Add multiple models one at a time under the same URL. Updating the address affects every custom model. Verify the new service before entering your key again. Keep credentials, query parameters and fragments out of the URL.

For Ollama, start the service on the host and install a model. The default base URL is `http://host.docker.internal:11434/v1`. On Linux, set a host address reachable from the container.

In **Settings → Model proxy**, choose a provider and enter an HTTP, HTTPS or SOCKS5 URL reachable from Docker. SOCKS5 requires a port. Enter any username and password separately, enable the proxy and save. Re-enter the password when changing the URL or username. Disabling keeps the configuration. Clearing removes it. Only chat requests for this provider use the proxy. Search, SMTP and Nginx are unaffected. Use a trusted proxy because plaintext HTTP requests can expose credentials and document excerpts.

To customize deployment defaults, copy [.env.example](.env.example) to `.env` if needed. Set `CUSTOM_BASE_URL` and `CUSTOM_MODEL` for a custom service, or `OLLAMA_BASE_URL` and `OLLAMA_MODEL` for a local server. The optional `DEEPSEEK_API_KEY` is a shared fallback for DeepSeek. Web chat uses your personal model key first. REST chat gives priority to the model key in the request. Apply changes with `docker compose up -d --wait`. A saved custom URL and model list take precedence over these defaults.

Source files, backups and indexed passages contain plaintext. Restrict access to the host and data volumes.

## REST API

Click your account at the bottom of the sidebar and select **Settings → Developer API**. Create a separate key for each client, copy it once and keep it in a private environment variable. Send `Authorization: Bearer <BlueKatt-Rag key>` to `http://127.0.0.1:8000/api/v1`. The `read` scope includes retrieval and source downloads, `chat` adds model calls and `write` adds modifications and deletions. REST and MCP use the same access rules.

- **Personal keys** use the current site library when `library_id` is omitted. An explicit ID must match that library. Both the key scope and current account permissions must allow the operation. Personal keys cannot manage libraries or rebuild the index.
- **Global keys** issued by admins with `api` permission cover all libraries within the key scope. Omitting `library_id` selects `default`. Legacy keys without an owner become global keys belonging to the site owner.
- Signing out leaves keys active. Each request checks the account and its permissions again. Removing the account invalidates its keys. Revoke exposed or unused keys.

Try the [Python client](examples/client.py) with the reading group note above. Run these commands from the project directory in Bash or Zsh and paste your read key at the prompt.

```sh
export BLUEKATT_API_KEY="$(python3 -c 'import getpass; print(getpass.getpass("Developer key > "))')"
python3 examples/client.py "reading group"
unset BLUEKATT_API_KEY
```

The Python example checks `BLUEKATT_API_KEY`, `BLUKATT_API_KEY`, `DAMIAO_API_KEY`, then `DAWANG_API_KEY` and uses the first variable that is set.

The chat endpoint returns JSON by default and streams NDJSON when `stream` is true. Set `"language":"en"` to request an English reply. The default is `zh`. Saved personal model keys are for signed-in web chat only. REST and MCP do not automatically use them. Supply a provider key separately in `X-Model-Key` for REST chat if required. See the [API examples](docs/API.md) for more requests.

## About the author and contributing

I’m [webber007](https://github.com/webber007). I love technology, sharing what I learn and the everyday pleasures of life, especially coming home to my cat.

If you have an idea, email me at [751441459@qq.com](mailto:751441459@qq.com) or [open an issue](https://github.com/webber007/bluekatt-rag/issues). I’d love to build this open-source RAG project with you. You could share an example of a search that missed the right passage, improve the setup instructions or [send a pull request](https://github.com/webber007/bluekatt-rag/pulls). Please use sample data and leave private documents and credentials out of public reports.

[API reference](http://127.0.0.1:8000/docs/en) · [Health](http://127.0.0.1:8000/healthz) · [Tests and contribution guide](CONTRIBUTING.md) · [Third-party notices](THIRD_PARTY.md)

The source release excludes local settings, library data, model weights and container images. Review the applicable upstream licenses before redistributing third-party components.

## Commercial use, modification and attribution

You can use, modify and redistribute BlueKatt-Rag under [Apache-2.0](LICENSE), including in paid products. If you distribute a derivative work, keep the applicable attribution notices from [NOTICE](NOTICE).

> 基于 BlueKatt-Rag / Based on BlueKatt-Rag

The simplest approach is to ship both `LICENSE` and `NOTICE`. You can also put the attribution in the accompanying source code or documentation, or in the part of your interface that normally displays third-party notices. Keep it readable. No homepage credit is required.

When redistributing, include a copy of the license, prominently mark the files you changed and retain applicable copyright, patent, trademark and attribution notices in any derivative source you distribute. See [Section 4 of Apache-2.0](https://www.apache.org/licenses/LICENSE-2.0) for the full conditions. [Third-party components](THIRD_PARTY.md) have their own terms.
