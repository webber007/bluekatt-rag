"""Offline TLS and install plan tests. No Docker daemon or ACME requests."""

import argparse
import io
import os
from pathlib import Path
import shutil
import ssl
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from scripts import install


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(redirect_stderr(io.StringIO()))
        self.env = self.root / ".env"
        self.env.write_text("RAG_PORT=9090\n")
        self.domain = "kb.example.com"
        self.args = argparse.Namespace(domain=self.domain, cert=None, key=None, email=None, dry_run=False)

    def test_domain_and_arguments(self):
        self.assertEqual(install.domain_name(" KB.Example.COM "), self.domain)
        for host in ("", "*.example.com", "example.com:443", "example.com/a", "127.0.0.1", "https://example.com",
                     "x..example.com", "a.b;return 200", "kb.example.com\nX=bad", "localhost", "x" * 64 + ".com"):
            with self.subTest(host=host), self.assertRaises(ValueError):
                install.domain_name(host)
        with patch.object(install, "install") as launch:
            for args in (["--domain", self.domain], ["--domain", self.domain, "--key", "a"],
                         ["--local", "--nginx"], ["--nginx"], ["--cert", "a", "--key", "b"]):
                with self.subTest(args=args), self.assertRaises(SystemExit):
                    install.main(args)
            launch.assert_not_called()

    def test_dry_run_is_inert(self):
        with patch.object(subprocess, "run") as run, patch.object(install, "prepare") as prepare:
            install.main(["--nginx", "--domain", self.domain, "--dry-run"])
            install.main(["--local", "--dry-run"])
            run.assert_not_called()
            prepare.assert_not_called()

    def test_auto_install_reuses_secret_and_preserves_local_data(self):
        with patch.object(subprocess, "run") as run:
            install.install(self.args, self.root)
            private = self.root / ".deploy/runtime.env"
            first = private.read_text()
            self.assertIn("BLUEKATT_CERT_MODE=acme", first)
            self.assertRegex(first, r"BLUEKATT_PROXY_TOKEN=[a-f0-9]{64}\n")
            token = first.strip().split("=")[-1]
            self.assertNotIn(token, str(run.call_args_list))
            self.assertNotIn(token, (self.root / ".deploy/acme.env").read_text())
            self.assertIn("certonly", str(run.call_args_list))
            install.install(self.args, self.root)
            self.assertEqual(first, private.read_text())
            self.args.domain = None
            install.install(self.args, self.root)
            self.assertNotIn("compose.domain.yaml", run.call_args.args[0])
            self.assertTrue(private.exists())
            self.assertEqual(self.env.read_text(), "RAG_PORT=9090\n")

    def test_owner_setup_code_is_private_independent_and_stable(self):
        directory = self.root / ".deploy"
        path = directory / "setup.env"
        with patch.object(subprocess, "run") as run, redirect_stdout(io.StringIO()) as output:
            install.install(self.args, self.root)
            saved = path.read_text()
            self.assertRegex(saved, r"^BLUEKATT_SETUP_TOKEN=[a-f0-9]{64}\n$")
            token = saved.strip().split("=")[1]
            if os.name == "posix":
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            proxy = (directory / "runtime.env").read_text()
            self.assertNotIn(token, proxy + (directory / "acme.env").read_text())
            install.install(self.args, self.root)
            self.assertEqual(path.read_text(), saved)
            self.assertIn(".deploy/setup.env", output.getvalue())
            self.assertNotIn(token, output.getvalue() + str(run.call_args_list))
            reused = proxy.split("BLUEKATT_PROXY_TOKEN=")[1].strip()
            path.write_text("BLUEKATT_SETUP_TOKEN=" + reused + "\n")
            install.prepare(directory, self.args)
            self.assertNotIn(reused, path.read_text())

    def test_upgrade_preserves_legacy_proxy_and_setup_tokens(self):
        folder = self.root / ".deploy"
        folder.mkdir()
        setup, proxy = "a" * 64, "b" * 64
        (folder / "setup.env").write_text(f"BLUKATT_SETUP_TOKEN={setup}\n")
        (folder / "runtime.env").write_text(
            f"BLUKATT_DOMAIN={self.domain}\nBLUKATT_CERT_MODE=acme\nBLUKATT_PROXY_TOKEN={proxy}\n")
        install.prepare(folder, self.args)
        host = f"BLUEKATT_DOMAIN={self.domain}\n"
        self.assertEqual((folder / "acme.env").read_text(), host)
        self.assertEqual((folder / "setup.env").read_text(), f"BLUEKATT_SETUP_TOKEN={setup}\n")
        self.assertEqual((folder / "runtime.env").read_text(),
                         host + f"BLUEKATT_CERT_MODE=acme\nBLUEKATT_PROXY_TOKEN={proxy}\n")

    @unittest.skipUnless(shutil.which("openssl"), "requires the local openssl CLI")
    def test_private_pem_pair_and_name(self):
        def pair(name):
            key, cert = self.root / f"{name}.key", self.root / f"{name}.pem"
            subprocess.run(["openssl", "req", "-nodes", "-x509", "-newkey", "rsa:2048", "-days", "1",
                            "-keyout", str(key), "-out", str(cert), "-subj", "/CN=" + name],
                           check=True, capture_output=True)
            return cert, key

        cert, key = pair(self.domain)
        _, other = pair("other.example.com")
        with self.assertRaises(ssl.SSLError):
            install.verify_pair(self.domain, cert, other)
        with self.assertRaises(ssl.SSLError):
            install.verify_pair("other.example.com", cert, key)
        self.args.cert, self.args.key = cert, key
        with patch.object(subprocess, "run") as run:
            install.install(self.args, self.root)
        self.assertNotIn("certonly", str(run.call_args_list))
        private = self.root / ".deploy"
        dest = private / "manual" / self.domain / "privkey.pem"
        self.assertEqual(dest.read_bytes(), key.read_bytes())
        if os.name == "posix":
            for path in (private, private / "runtime.env", dest):
                self.assertEqual(path.stat().st_mode & 0o077, 0)

    def test_reject_symlinked_deployment_directory(self):
        if os.name != "posix":
            self.skipTest("POSIX symlinks")
        (self.root / ".deploy").symlink_to(self.root)
        with self.assertRaises(ValueError):
            install.install(self.args, self.root)
        self.assertFalse((self.root / "runtime.env").exists())
