import codecs
import unittest

from app.textprep import clean_filename, decode_txt, split_text


class TextPrepTests(unittest.TestCase):
    def test_filename(self):
        self.assertEqual(clean_filename(r"C:\fakepath\测试.TxT"), "测试.TxT")
        self.assertEqual(clean_filename("../目录/产品.txt "), "产品.txt")
        self.assertEqual(clean_filename("../目录/产品.v2.MD"), "产品.v2.MD")
        self.assertEqual(clean_filename("手册.MarkDown "), "手册.MarkDown")
        for name in ("", ".txt", "file.txt.exe", "a\x00.txt", "a\n.txt", "a\u202e.txt",
                     ".md", ".markdown", "file.md.exe", "file.mdx", "a\x00.md"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                clean_filename(name)

    def test_encodings_and_line_endings(self):
        text = "文档\r\n第一行\r第二行"
        for codec in ("utf-8", "utf-8-sig", "utf-16", "gb18030", "gbk"):
            with self.subTest(codec=codec):
                self.assertEqual(decode_txt(text.encode(codec)), "文档\n第一行\n第二行")
        self.assertEqual(decode_txt(codecs.BOM_UTF16_BE + "你好".encode("utf-16-be")), "你好")

    def test_invalid_content(self):
        for data in (b"", b" \n\t", codecs.BOM_UTF8, b"abc\0def", b"\xff", b"%PDF-1.5\n"):
            with self.subTest(data=data), self.assertRaises(ValueError):
                decode_txt(data)

    def test_boundaries(self):
        self.assertEqual(split_text("短文"), ["短文"])
        self.assertEqual(split_text(" \n\t"), [])
        for sep in ("\n\n", "\n", "。", ". "):
            with self.subTest(sep=sep):
                first, second = split_text("甲" * 300 + sep + "乙" * 300)
                self.assertEqual(first, "甲" * 300 + sep.strip())
                self.assertTrue(second.startswith("甲"))
                self.assertTrue(second.endswith("乙" * 300))

    def test_long_unbroken_text(self):
        text = "0123456789" * 2000
        chunks = split_text(text)
        self.assertTrue(all(0 < len(chunk) <= 420 for chunk in chunks))
        self.assertEqual(chunks[0] + "".join(c[60:] for c in chunks[1:]), text)
        self.assertEqual(split_text("开头" + "\n" * 10000 + "结尾"), ["开头", "结尾"])
