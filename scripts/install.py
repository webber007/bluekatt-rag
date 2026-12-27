"""Install a local Compose stack or add Nginx with one HTTPS hostname."""

import argparse
from pathlib import Path
import re
import secrets
import ssl
import subprocess
import sys
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parents[1]


def domain_name(raw):
    try:
        name = raw.strip().encode("idna").decode("ascii").lower()
    except UnicodeError:
        name = ""
    label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    if len(name) > 253 or not re.fullmatch(rf"(?:{label}\.)+{label}", name) or name.rsplit(".", 1)[-1].isdigit():
        raise ValueError("请输入域名，不含协议、端口、路径或通配符。 Enter a DNS hostname only.")
    return name


def verify_pair(domain, cert, key):
    """Check a PEM pair, name and validity dates with a local TLS handshake."""
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(cert, key, password=b"")
    # Trust this bundle for validation only. Browser trust is the operator's responsibility.
    client = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    client.load_verify_locations(cafile=str(cert))
    client.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
    send, receive = ssl.MemoryBIO(), ssl.MemoryBIO()
    peer = server.wrap_bio(send, receive, server_side=True)
    browser = client.wrap_bio(receive, send, server_hostname=domain)
    for _ in range(8):
        try:
            browser.do_handshake()
            return
        except ssl.SSLWantReadError:
            pass
        try:
            peer.do_handshake()
        except ssl.SSLWantReadError:
            pass
    raise ValueError("证书校验失败。 Could not validate this certificate.")


def directory(path, mode=0o700):
    if path.is_symlink():
        raise ValueError("Unsafe deployment directory")
    path.mkdir(mode=mode, exist_ok=True)
    path.chmod(mode)
    return path


def write_private(path, data):
    if path.is_symlink():
        raise ValueError("Unsafe deployment file")
    with NamedTemporaryFile(dir=path.parent, delete=False) as fp:
        temporary = Path(fp.name)
        try:
            fp.write(data)
            fp.close()
            temporary.chmod(0o600)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def setup_code(folder, proxy_secret):
    # The first-owner code belongs only to the API. Preserve it across upgrades
    # but never accept a proxy credential as a valid enrollment secret.
    path = folder / "setup.env"
    if path.is_symlink():
        raise ValueError("Unsafe setup file")
    previous = path.read_bytes() if path.is_file() else b""
    saved = re.fullmatch(rb"BLUE?KATT_SETUP_TOKEN=([a-f0-9]{64})\n?", previous)
    code = saved.group(1).decode("ascii") if saved else None
    if not code or code == proxy_secret:
        code = secrets.token_hex(32)
    write_private(path, f"BLUEKATT_SETUP_TOKEN={code}\n".encode("ascii"))


def prepare(folder, args):
    directory(folder)
    runtime = folder / "runtime.env"
    if runtime.is_symlink():
        raise ValueError("Unsafe runtime file")
    previous = runtime.read_text("ascii") if runtime.is_file() else ""
    # Upgrade legacy files in place, preserving valid credentials.
    values = dict(line.split("=", 1) for line in previous.splitlines() if "=" in line)
    secret = values.get("BLUEKATT_PROXY_TOKEN", values.get("BLUKATT_PROXY_TOKEN", ""))
    if not re.fullmatch(r"[a-f0-9]{64}", secret):
        secret = secrets.token_hex(32)
    manual = directory(folder / "manual")
    directory(folder / "letsencrypt")
    directory(folder / "webroot", 0o755)  # Nginx workers must be able to read ACME challenges.
    if args.cert:
        dst = directory(manual / args.domain)
        write_private(dst / "fullchain.pem", args.cert.read_bytes())
        write_private(dst / "privkey.pem", args.key.read_bytes())
    host = "BLUEKATT_DOMAIN=" + args.domain + "\n"
    mode = "manual" if args.cert else "acme"
    setup_code(folder, secret)
    write_private(folder / "acme.env", host.encode("ascii"))
    write_private(runtime, (host + f"BLUEKATT_CERT_MODE={mode}\nBLUEKATT_PROXY_TOKEN={secret}\n").encode("ascii"))


def install(args, root=ROOT):
    folder = root / ".deploy"
    base = ["docker", "compose", "-f", "compose.yaml"]
    proxy = base + ["-f", "compose.domain.yaml", "--profile", "acme"]

    def run(command):
        subprocess.run(command, cwd=root, check=True)

    managed = (folder / "runtime.env").is_file()
    if not args.domain:
        print("仅本机 / Local only · 127.0.0.1")
        if args.dry_run:
            return
        if managed:
            # Compose validates env files even when removing an older proxy.
            if not (folder / "setup.env").is_file():
                directory(folder)
                setup_code(folder, None)
            run(proxy + ["rm", "--stop", "--force", "nginx", "certbot"])
        run(base + ["up", "-d", "--build", "--wait"])
        return

    if args.cert:
        verify_pair(args.domain, args.cert, args.key)
    mode = "已有 PEM 证书 / supplied PEM" if args.cert else "自动签发与续期 / Let's Encrypt"
    print(f"Nginx · https://{args.domain} · {mode}")
    if args.dry_run:
        return
    prepare(folder, args)
    run(proxy + ["config", "--quiet"])
    if managed:
        run(proxy + ["rm", "--stop", "--force", "certbot"])
    # Start only the dependencies and proxy. With no certificate the proxy
    # serves HTTP-01 challenges and redirects, never the application over HTTP.
    run(proxy + ["up", "-d", "--build", "--wait", "nginx"])
    if not args.cert:
        contact = ["--email", args.email] if args.email else ["--register-unsafely-without-email"]
        run(proxy + ["run", "--rm", "--no-deps", "--entrypoint", "certbot", "certbot",
                     "certonly", "--webroot", "-w", "/var/www/acme", "--cert-name", args.domain,
                     "-d", args.domain, "--non-interactive", "--agree-tos", "--keep-until-expiring", *contact])
    # Re-read mounted certificate files, including when only a PEM pair changed.
    run(proxy + ["up", "-d", "--no-deps", "--force-recreate", "--wait", "nginx"])
    run(proxy + ["exec", "-T", "nginx", "sh", "-ec", "grep -q 'listen 443 ssl' /etc/nginx/conf.d/default.conf && nginx -t -q"])
    if not args.cert:
        run(proxy + ["up", "-d", "--no-deps", "certbot"])
    print(f"已启用 HTTPS / HTTPS enabled · https://{args.domain}")
    print("首次通过域名创建主管理员时，请从 .deploy/setup.env 读取 BLUEKATT_SETUP_TOKEN 的值。"
          "创建成功后验证码失效，本机初始化无需验证码。")
    print("For first-time owner setup over HTTPS, use the BLUEKATT_SETUP_TOKEN value in .deploy/setup.env. "
          "It expires after setup. Local setup needs no code.")


def ask(args):
    if input("启用 Nginx 域名代理？ Enable Nginx for HTTPS? [y/N] ").strip().lower() not in {"y", "yes", "是"}:
        args.local = True
        return
    args.nginx = True
    args.domain = input("域名 / Domain > ").strip()
    cert = input("完整证书链 PEM 路径，留空自动签发 / Certificate chain path, blank for Let's Encrypt > ").strip()
    if cert:
        args.cert = Path(cert).expanduser()
        args.key = Path(input("私钥 PEM 路径 / Private key path > ").strip()).expanduser()
    else:
        args.email = input("可选联系邮箱 / Optional email > ").strip()
        print("https://letsencrypt.org/repository/")
        args.agree_tos = input("同意订户协议？ Accept the subscriber agreement? [y/N] ").lower() in {"y","yes","是"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", action="store_true", help="Use the loopback API only, disabling the managed proxy")
    parser.add_argument("--nginx", action="store_true", help="Enable Nginx (implied by --domain)")
    parser.add_argument("--domain", help="DNS name, without a URL scheme or port")
    parser.add_argument("--cert", type=Path, help="Existing PEM certificate chain")
    parser.add_argument("--key", type=Path, help="Matching unencrypted PEM private key")
    parser.add_argument("--email", help="Optional contact address for Let's Encrypt")
    parser.add_argument("--agree-tos", action="store_true", help="Accept the Let's Encrypt subscriber agreement")
    parser.add_argument("--dry-run", action="store_true", help="Validate only. No files, network or Docker changes")
    argv = sys.argv[1:] if argv is None else argv
    args = parser.parse_args(argv)
    try:
        if not argv:
            ask(args)
        if args.local and (args.nginx or args.domain is not None):
            parser.error("--local cannot be used with --domain or --nginx")
        if args.domain is not None:
            args.domain = domain_name(args.domain)
        elif args.nginx or args.cert or args.key or args.email or args.agree_tos:
            parser.error("--domain is required")
        if bool(args.cert) != bool(args.key):
            parser.error("Provide both --cert and --key")
        if args.cert and (args.email or args.agree_tos):
            parser.error("Use either supplied certificates or Let's Encrypt")
        if args.domain and not args.cert and not args.agree_tos and not args.dry_run:
            parser.error("Review https://letsencrypt.org/repository/ and accept with --agree-tos")
        if args.email and not re.fullmatch(r"[^\s@-][^\s@]*@[^\s@]+", args.email):
            parser.error("Invalid contact email")
        install(args)
    except (OSError, ValueError, EOFError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
