# 参与开发 · Contributing

欢迎提交缺陷复现、测试、文档和功能改进。启动与使用说明见 [README](README.md)。

We welcome bug reports, tests, documentation and code changes. See the [README](README.md) for setup and usage.

## 本地验证 · Local checks

请在单独的开发副本中工作，使用空的 `data/` 目录和虚构文档。示例中的 Compose 项目名和端口会隔离容器、命名卷和端口。项目名不能隔离挂载到宿主机的文件夹。请在项目根目录的同一个终端中运行以下命令。

Use a separate working copy with an empty `data/` directory and synthetic documents. A separate Compose project and port isolate containers and named volumes. Bind mounts still point to the working copy. Run the commands below from the project root in one shell.

```sh
export COMPOSE_PROJECT_NAME=bluekatt-dev
export RAG_PORT=18000
docker compose config --quiet
docker compose up -d --build --wait
curl -fsS http://127.0.0.1:18000/healthz
```

首次启动会下载向量模型。`/healthz` 仅检查服务和索引。请在[开发页面](http://127.0.0.1:18000/)按向导创建测试主管理员，模型步骤选「稍后设置」。在同一浏览器打开[详细状态](http://127.0.0.1:18000/api/health)，等返回 `"embedding":"ready"` 后再运行完整测试。测试使用独立的 Qdrant 集合和模拟的聊天接口，无需真实 API Key。修改代码后重新执行构建命令，再运行测试。

The first run downloads the embedding model. The public `/healthz` endpoint checks service and index availability. Create a test owner in [the development app](http://127.0.0.1:18000/). Choose **Set up later** at the model step. Open [detailed health](http://127.0.0.1:18000/api/health) in that browser. Wait for `"embedding":"ready"` before running the full suite. Tests use isolated Qdrant collections and mocked chat responses. No API key is needed. Rebuild the container after code changes.

```sh
docker compose run --rm --no-deps -e RUN_INTEGRATION=1 \
  -v "$PWD/tests:/srv/tests:ro" \
  -v "$PWD/examples:/srv/examples:ro" api python -m unittest discover -s tests -v
```

按 [MCP 指南](docs/MCP.md)在测试实例创建临时 `read` 密钥。确认复制的配置指向 `http://127.0.0.1:18000/mcp`，使用 Python 示例时先执行 `export BLUEKATT_PORT=18000`。验证只读客户端能查到示例原文且看不到 `add_note`。用单独的 `write` 测试密钥验证新增笔记，然后撤销两个密钥并确认后续请求被拒绝。

Follow the [MCP guide](docs/MCP.md) to create a temporary `read` key on the test instance. Check that the copied URL is `http://127.0.0.1:18000/mcp`. Run `export BLUEKATT_PORT=18000` before using the Python examples. Verify that the read client finds the sample text and cannot see `add_note`. Try creating a note with a separate test `write` key. Revoke both keys and verify that subsequent requests fail.

## 设置与权限测试 · Settings and access checks

建议用两个独立浏览器配置分别登录主管理员和测试成员。检查侧栏左下角的账号是否左对齐，鼠标悬停时是否显示底色。点击账号，确认菜单向上展开、角色正确且「设置」和「退出登录」均可用。检查中英文和窄屏布局。

1. 在「外观与语言」修改标题、头像和默认语言，核对登录页与侧栏。验证个人语言偏好优先，再用新浏览器配置检查默认语言。已有管理员时不应再次出现向导。另用干净实例和虚构模型密钥完成向导。确认只发布所选模型，创建主管理员的请求不含密钥，登录后才通过独立请求保存。
2. 用虚构邮箱提交注册申请，确认审批前登录被拒绝。在「成员权限」批准申请，只授予检索权限。检查界面和后端均拒绝上传、删除和管理操作。改权后确认旧会话失效。
3. 邮件自动化测试应模拟 SMTP。检查错误码、过期、重发冷却、重复验证及注册模式切换。「注册与邮件 → 发送测试邮件」会真实发信，手动联调时先征得收件人同意并核对地址。
4. 确认聊天侧栏不显示知识库名称、文档数量或上传框。在「设置 → 知识库设置」分别测试点击和拖放上传，回到聊天框限定文档范围并检索。在「知识库设置」切换当前库，打开旧历史应为只读。在「模型设置 → 可用模型」添加并移除测试模型，确认发送按钮旁的选项同步变化，网页和 REST 均拒绝已移除的模型。
5. 分别用个人和全库密钥调用 REST 与 MCP。切库后省略 `library_id`，确认个人密钥跟随当前库、全库密钥仍使用 `default`。检查个人密钥显式跨库访问失败。收回上传权限后再次调用，确认不能新增笔记。
6. 用模拟响应验证统计和限量的四种组合、多人赠送、并发预留、断流、估算与单次输出上限。检查网页和 REST 共用余额，MCP 只计次数。代理测试使用本地模拟服务，检查切换服务、地址或账号后凭证不会误发。
7. 修改域名安装流程时先按 [HTTPS 指南](docs/HTTPS.md)用 `--dry-run` 验证输入，测试中请勿签发真实证书。
8. 用模拟服务验证个人模型密钥。换浏览器登录同一账号后应可使用，页面不回显密钥，换账号、服务或端点后不会串用。确认 REST 和 MCP 不会自动使用网页密钥。检查旧版浏览器密钥需点击「保存并选用」才会迁移，退出登录后保留账号密钥，主动清除或删除账号后移除对应密钥。

Use separate browser profiles for the owner and a test member. Check that the account at the bottom of the sidebar is left-aligned and highlights on hover. Click it and verify that the menu opens upward, shows the correct role and offers working **Settings** and **Sign out** actions. Check both languages and a narrow screen.

1. In **Appearance**, change the name, logo and default language. Check the sign-in page and sidebar. Verify that personal language preferences take priority and a fresh browser profile uses the site default. Existing deployments should skip the wizard. On another fresh instance, pick a model and enter a fake provider key. Verify that only the selected model is published. Check that the owner creation request omits the key and that a separate authenticated request saves it after sign-in.
2. Request access using a fictional email. Confirm that sign-in fails until approval. In **Members & roles**, grant only search. Verify that the UI and server block uploads, deletions and administrative actions. Changing permissions should invalidate earlier sessions.
3. Mock SMTP in automated tests. Cover incorrect codes, expiry, resend limits, reuse and switching registration methods. **Sign-up & email → Send test email** delivers a real message. Obtain permission and verify the recipient before any live test.
4. Check that the chat sidebar omits the library name, document count and upload box. Test both file selection and drag and drop in **Settings → Libraries**, then return to chat and search within one document. Change the active library in **Libraries** and check that previous chats are read-only. Add and remove a test model under **Models → Allowed models**. Confirm the choices beside Send update and both the web app and REST reject the removed model.
5. Test personal and global keys with both REST and MCP. Switch libraries and omit `library_id`. Personal keys should follow the active library. Global keys should still use `default`. Verify that personal keys cannot explicitly cross libraries or add notes after upload permission is removed.
6. Mock model responses to test all four combinations of tracking and quotas, bulk grants, concurrent reservations, disconnects, estimates and output limits. Verify that web and REST share credit and MCP only counts calls. Use a local proxy mock to check credential isolation across providers, addresses and users.
7. For installer changes, follow the [HTTPS guide](docs/HTTPS.md) to validate inputs with `--dry-run`. Keep live certificate issuance out of tests.
8. Test personal model keys with a mock provider. A saved key should work in another browser for the same account without appearing in the UI. Check isolation across accounts, providers and endpoints. Verify that REST and MCP never reuse the saved key automatically. A legacy browser key should migrate only after **Save and use**. Signing out should keep saved keys. Clearing a key or deleting an account should remove the corresponding keys.

验证完成后在同一个终端运行 `docker compose down`。 / Run `docker compose down` in the same terminal when finished.

## 提交前 · Before submitting

- 一个改动聚焦一个问题。说明复现方式、预期行为、实际结果和已运行的测试。修改数据格式时说明已有数据如何升级和恢复。
- 只用虚构资料复现问题。请勿提交 `.env`、`data/`、`.deploy/`、证书私钥、模型缓存、备份或浏览器配置。清除截图和日志中的密钥、授权头、文档内容、文件路径及聊天记录。不要公开粘贴完整的 `docker compose config` 输出。
- 新增依赖时请更新 [第三方清单](THIRD_PARTY.md)。确认你有权按[项目许可](LICENSE)提交相关代码和素材。
- Keep each change focused. Include reproduction steps, expected and actual results, and test commands. Explain migration and recovery for changes to stored data.
- Use synthetic examples. Exclude `.env`, `data/`, `.deploy/`, private keys, model caches, backups and browser profiles. Redact credentials, headers, document text, private paths and chat history from logs and screenshots. Avoid posting expanded Compose configuration.
- Update the [third-party inventory](THIRD_PARTY.md) when adding dependencies. Make sure contributions can be shared under the [project license](LICENSE).

## 打包源码 · Source release

源码包根目录和 API 镜像的 `/srv/` 目录都应包含 [LICENSE](LICENSE)、[NOTICE](NOTICE) 和 [THIRD_PARTY.md](THIRD_PARTY.md)。发布前核对这三个文件的内容与本次发布的源码一致。

Check that the source archive root and the API image’s `/srv/` directory contain identical copies of `LICENSE`, `NOTICE` and `THIRD_PARTY.md` from the release.

在项目根目录运行 `python3 scripts/package.py`，按清单生成 `dist/bluekatt-rag-0.4.2.zip` 和 SHA-256 校验文件。发布前检查归档中的文件、截图和示例均不包含真实个人资料、邮箱、SMTP 和模型代理凭证、个人模型密钥、加密主密钥、部署码或内部地址。不要压缩整个工作目录。

Run `python3 scripts/package.py` at the project root. The script packages an explicit selection of source paths in `dist/bluekatt-rag-0.4.2.zip` and writes a SHA-256 checksum. Inspect the archive, images and examples for personal data, email addresses, SMTP and model proxy credentials, personal model keys, encryption master keys, setup codes and private endpoints before publication.
