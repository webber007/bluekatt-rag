"""Exercise the disk layout and rollback without connecting to user services."""
import hashlib
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from uuid import UUID

from app.catalog import Catalog, Conflict
from app.textprep import split_text


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.index = Mock()
        self.index.list_documents.return_value = []
        self.c = Catalog(self.root, self.index)
        self.c.start()

    def add(self, text="测试", name="资料.md"):
        return self.c.add("default", "file", name, text.encode(), text)

    def test_restore_and_rescan(self):
        doc = self.add()
        file = self.root / "knowledge/默认知识库/资料.md"
        self.assertEqual(file.read_text(), "测试")
        file.write_text("外部更新")
        with self.assertRaises(Conflict):
            self.c.delete(doc["id"])
        self.c.rescan()
        self.assertEqual(self.c.source(doc["id"])[1], "外部更新".encode())
        with self.assertRaises(Conflict):
            self.c.edit(doc["id"], "旧版本.md", "旧页面更新", "default", doc["revision"])
        (self.root / "knowledge/新库").mkdir()
        (self.root / "knowledge/新库/新增.txt").write_text("磁盘新增")
        self.assertEqual(self.c.rescan()["indexed"], 2)
        self.index.reset_mock()
        restored = Catalog(self.root, self.index)
        restored.start()
        self.assertEqual(self.index.index_document.call_count, 2)
        self.assertEqual(restored.list()[0]["id"], doc["id"])
        self.assertEqual(len(restored.libraries()), 2)
        file.unlink()
        self.assertEqual(restored.rescan()["indexed"], 1)

    def test_refuse_unsafe_paths_and_links(self):
        for name in ("..", ".hidden", "a/b", "a\\b", " "):
            with self.assertRaises(ValueError):
                self.c.change_library(name)
        link = self.root / "knowledge/默认知识库/不可导入.md"
        link.symlink_to(self.root / "config/catalog.json")
        self.assertEqual(self.c.rescan()["indexed"], 0)
        doc = self.add()
        with self.assertRaises(ValueError):
            self.c.edit(doc["id"], "../x.md", "越界", "default", doc["revision"])
        self.assertFalse((self.root / "knowledge/x.md").exists())

    def test_index_error_rolls_back(self):
        doc = self.add()
        self.index.index_document.side_effect = [RuntimeError("index"), None]
        with self.assertRaises(RuntimeError):
            self.c.edit(doc["id"], "改名.md", "新文本", "default", doc["revision"])
        self.assertEqual(self.c.source(doc["id"])[1], "测试".encode())
        self.assertFalse((self.root / "knowledge/默认知识库/改名.md").exists())

    def test_missing_mount_does_not_erase_existing_index(self):
        self.index.list_documents.return_value = [{"id": "unrelated"}]
        with self.assertRaisesRegex(ValueError, "挂载"):
            Catalog(self.root / "missing", self.index).start()
        self.index.delete.assert_not_called()

    def test_legacy_once_only(self):
        text = "图书馆借阅" * 200 + "结束"
        key = str(UUID(bytes=hashlib.sha256(text.encode()).digest()[:16]))
        chunks = split_text(text)
        group = [{"chunk_index": i, "text": chunk} for i, chunk in enumerate(chunks, 1)]
        group[0]["metadata"] = {"id": key, "filename": "旧文件.md", "chunks": len(chunks), "created_at": "2025"}
        new_root = self.root / "import"
        legacy = Catalog(new_root, self.index)
        with patch("app.catalog.legacy_documents", return_value=[group]) as load:
            legacy.start("unused")
            self.assertTrue(legacy.list()[0]["verified"])
            self.assertTrue(legacy.list()[0]["recovered"])
            self.assertEqual(legacy.source(key)[1], text.encode())
            legacy.delete(key)
            reloaded = Catalog(new_root, self.index)
            reloaded.start("unused")
            load.assert_called_once()
            self.assertFalse(reloaded.list())
