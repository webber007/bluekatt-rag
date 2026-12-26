import os
import stat
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

from app.access import AccessKeys


class AccessKeyTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())) / "data"
        self.keys = AccessKeys(self.root)

    def test_creation_persistence_and_revocation(self):
        self.assertEqual(self.keys.list(), [])
        catalog = self.root / "config/catalog.json"
        catalog.write_text("{}", encoding="utf-8")
        issued = self.keys.create("  我的应用  ", "chat")
        key = issued.pop("key")
        self.assertRegex(key, r"^dw_[A-Za-z0-9_-]{43}$")
        self.assertEqual(issued["name"], "我的应用")
        self.assertEqual(issued["prefix"], key[:11])
        self.assertTrue(UUID(issued["id"]))
        self.assertIsNotNone(datetime.fromisoformat(issued["created_at"]).tzinfo)
        self.assertEqual(set(issued), {"id", "name", "prefix", "scope", "created_at"})
        reopened = AccessKeys(self.root)
        self.assertEqual(reopened.list(), [issued])
        self.assertEqual(reopened.authenticate(key), "chat")
        for file in self.root.rglob("*"):
            if file.is_file():
                self.assertNotIn(key.encode(), file.read_bytes())
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(reopened.path.stat().st_mode), 0o600)
        reopened.revoke(issued["id"])
        self.assertIsNone(self.keys.authenticate(key))
        self.assertEqual(self.keys.list(), [])
        with self.assertRaises(LookupError):
            self.keys.revoke(issued["id"])
        self.assertEqual(catalog.read_text(encoding="utf-8"), "{}")

    def test_invalid_input_and_scoped_credentials(self):
        for name in (None, "", "  ", "\n", "a\nb", "x\x00y", "x\u202ey", "字" * 49):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.keys.create(name, "read")
        for scope in (None, "READ", "", "admin", " read", []):
            with self.subTest(scope=scope), self.assertRaises(ValueError):
                self.keys.create("名称", scope)
        first = self.keys.create("字" * 48, "read")
        second = self.keys.create("O'Reilly", "write")
        self.assertEqual([k["id"] for k in self.keys.list()], [second["id"], first["id"]])
        self.assertEqual(self.keys.authenticate(first["key"]), "read")
        self.assertEqual(self.keys.authenticate(second["key"]), "write")
        for bad in (None, "", 1, first["prefix"], first["key"] + " ", first["key"][:-1] + "!",
                    first["key"][:11] + second["key"][11:], "dw_" + "汉" * 43):
            self.assertIsNone(self.keys.authenticate(bad))
        with self.assertRaises(LookupError):
            self.keys.revoke("' OR 1=1 --")
        self.keys.revoke(first["id"])
        self.assertEqual(self.keys.authenticate(second["key"]), "write")

    def test_concurrent_writes_across_instances(self):
        other = AccessKeys(self.root)
        with ThreadPoolExecutor(max_workers=8) as pool:
            items = list(pool.map(lambda i: (self.keys, other)[i % 2].create("测试", "read"), range(24)))
            self.assertEqual(len({k["key"] for k in items}), len(items))
            self.assertCountEqual([k["id"] for k in self.keys.list()], [k["id"] for k in items])
            list(pool.map(other.revoke, [k["id"] for k in items[::2]]))
            actual = list(pool.map(self.keys.authenticate, [k["key"] for k in items]))
            self.assertEqual(actual, [None, "read"] * 12)

    @unittest.skipIf(os.name != "posix", "symlink creation may need privileges")
    def test_reject_symlinks(self):
        other = self.root / "other"
        other.mkdir()
        (other / "config").symlink_to(self.root / "config")
        with self.assertRaises(ValueError):
            AccessKeys(other)
        self.keys.path.unlink()
        self.keys.path.symlink_to(self.root / "unrelated")
        with self.assertRaises(ValueError):
            AccessKeys(self.root)
        with self.assertRaises(ValueError):
            self.keys.list()
        self.assertFalse((self.root / "unrelated").exists())
