# 可选 Nginx 与 HTTPS · Optional HTTPS with Nginx

默认命令 `docker compose up -d --build` 只将应用端口绑定到本机。要用一个域名提供 HTTPS 服务，请在项目根目录运行 `python3 scripts/install.py`，按提示选择 Nginx。脚本需要 Python 3.10+ 和 Docker Compose v2，保留原来的 `.env`、知识库、账号和数据卷。

The default Compose command binds the app to loopback. To enable HTTPS for one hostname, run `python3 scripts/install.py` at the project root and choose Nginx. The installer requires Python 3.10+ and Docker Compose v2. It preserves the existing `.env`, libraries, accounts and volumes.

## 准备 · Before enabling public access

- 将示例域名换成你控制的域名。设置 DNS 的 A 记录。如果发布了 AAAA 记录，IPv6 也要能访问服务器。确保宿主机 TCP 80、443 端口空闲且允许外部访问。保留 API 的本机绑定和 Qdrant 的内部网络配置。此方案假设访客直接连接 Nginx。
- Replace the sample hostname with your own. Set its DNS A record. If you publish an AAAA record, make the server reachable over IPv6 too. The host needs TCP ports 80 and 443 available and reachable. Keep the API on loopback and Qdrant on its internal network. This configuration assumes clients connect directly to Nginx.

## 使用已有证书 · Import a certificate

使用完整证书链和匹配的无密码 PEM 私钥。脚本在内存中校验证书和私钥是否匹配、日期是否有效、域名是否匹配。请另行确认目标浏览器信任签发机构。先用 `--dry-run` 验证输入，不会写入配置、启动容器或访问网络。正式安装时去掉它。

Use a full PEM chain and matching unencrypted PEM key. The installer checks the pair, hostname and validity dates with an in-memory TLS handshake. Check browser trust separately. Run with `--dry-run` to validate inputs without writing configuration, running Docker or contacting a network. Remove the flag to install.

```sh
python3 scripts/install.py --nginx --domain kb.example.com \
  --cert /secure/fullchain.pem --key /secure/privkey.pem --dry-run
python3 scripts/install.py --nginx --domain kb.example.com \
  --cert /secure/fullchain.pem --key /secure/privkey.pem
```

手动证书会复制到 `.deploy/manual/`，原文件更新后请再次执行安装命令。可使用现有证书在内网部署。

Manual certificates are copied to `.deploy/manual/`. Repeat the install command when you replace the source files. This mode also works on private networks.

## 自动签发和续期 · Let’s Encrypt

自动签发需要公网域名。阅读 [Let’s Encrypt 订户协议](https://letsencrypt.org/repository/)，同意后才使用 `--agree-tos`。联系邮箱可选。传入 `--domain` 会自动启用 Nginx。

Automatic issuance requires a public hostname. Review the [Let’s Encrypt subscriber agreement](https://letsencrypt.org/repository/) before using `--agree-tos`. The contact email is optional. Specifying `--domain` enables Nginx.

```sh
python3 scripts/install.py --domain kb.example.com --agree-tos --email admin@example.com
```

Nginx 的 80 端口为 [Certbot webroot 验证](https://eff-certbot.readthedocs.io/en/stable/using.html#webroot)提供文件，其他请求转到 HTTPS。只有 443 端口代理应用。首次签发失败时，检查 DNS、防火墙和路由器端口转发，修复后重试。保持 80 端口可达，Certbot 每 12 小时检查是否需要续期。Nginx 每分钟检查证书链接是否变化，验证新配置后[平滑重载](https://nginx.org/en/docs/control.html)。

Nginx serves [Certbot webroot challenges](https://eff-certbot.readthedocs.io/en/stable/using.html#webroot) on port 80 and redirects other requests to HTTPS. Only port 443 proxies the app. If issuance fails, check DNS, firewall rules and port forwarding before retrying. Leave port 80 accessible. Certbot checks for renewal every 12 hours. Nginx checks for updated certificate links each minute and [reloads gracefully](https://nginx.org/en/docs/control.html) after validating the new configuration.

## 首次创建主管理员 · Set up the first owner

完成安装后，打开自己的 HTTPS 域名，确认浏览器信任该站点的证书。在服务器上使用私密编辑器打开 `.deploy/setup.env`，只复制 `BLUEKATT_SETUP_TOKEN=` 后面的 64 位验证码，填入首次安装向导。请勿把验证码放在网址、日志或聊天记录中。安装脚本不会在终端显示验证码。

After installation, open your HTTPS site and verify that your browser trusts its certificate. Open `.deploy/setup.env` privately on the server. Copy only the 64 characters following `BLUEKATT_SETUP_TOKEN=` into the first-run wizard. Keep the code out of URLs, logs and chat messages. The installer never prints it.

旧版配置中的 `BLUKATT_SETUP_TOKEN` 仍然有效。验证码仅供 API 服务使用，创建主管理员后即失效。重复安装会保留现有部署码，已有主管理员直接登录即可。在服务器本机打开 [127.0.0.1:8000](http://127.0.0.1:8000/) 初始化无需验证码。若改过 `RAG_PORT`，请使用对应端口。

Earlier installations can still use `BLUKATT_SETUP_TOKEN`. Only the API receives the code. It stops working once the owner account exists. Reinstalling preserves the deployment code. Existing owners can sign in as usual. Local setup at [127.0.0.1:8000](http://127.0.0.1:8000/) on the server requires no code. Adjust the port if you changed `RAG_PORT`.

## 维护和关闭 · Maintenance

- 访问 `https://kb.example.com/healthz` 检查应用。切换到域名后重新登录同一账号，即可继续使用此部署上已保存的个人模型密钥。聊天记录、偏好和未迁移的旧密钥按网站隔离。迁移旧密钥时，请在原浏览器的原地址进入「设置 → 模型设置 → 个人密钥」，选择对应服务并点击「保存并选用」。先核对注册方式、成员权限及模型用量限制，再开放注册。
- Visit `https://kb.example.com/healthz` to check the app. Sign in with the same account on the new hostname to keep using personal model keys saved on this deployment. Chats, preferences and unmigrated keys stay with the original site. To migrate an old key, open **Settings → Models → Personal keys** at the original address in the original browser, select the provider and click **Save and use**. Review registration, permissions and usage limits before opening sign-ups.
- 升级时重复执行所选安装命令，确保 API 和 Nginx 同时读取代理设置。排查时可用下面的状态与日志命令。请勿公开完整 `docker compose config`、容器环境、`nginx -T` 或日志。将 `.deploy/` 目录及其备份视为机密，它包含私钥、ACME 账号及代理凭证。原始私钥也请放在仓库外。
- Repeat the chosen installation command for upgrades so both the API and Nginx load the proxy settings. Use the status and log commands below to troubleshoot. Keep full Compose configuration, container environments, `nginx -T` output and logs private. Protect `.deploy/` and its backups. They contain private keys, ACME account data and proxy credentials. Keep the original private key outside the repository.

```sh
docker compose -f compose.yaml -f compose.domain.yaml --profile acme ps
docker compose -f compose.yaml -f compose.domain.yaml --profile acme logs --tail 50 nginx certbot
```

要关闭托管的 Nginx 和 Certbot，执行下面的命令。应用恢复本机访问，已保存的证书、代理配置和知识库数据都会保留。

Run this command to remove the managed Nginx and Certbot containers and restore loopback access. Certificates, proxy configuration and library data remain on disk.

```sh
python3 scripts/install.py --local
```
