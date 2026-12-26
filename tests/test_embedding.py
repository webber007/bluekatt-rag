import math
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.embedding import Encoder, sparse, sparse_query
from scripts.fetch_model import fetch_model, model_ready


class EmbeddingTests(unittest.TestCase):
    def test_sparse_identifiers_and_normalization(self):
        document = sparse("发货时间为 24 小时，订单号 ABC-12")
        query = sparse_query("发货 ＡｂＣ")
        self.assertEqual(query, sparse_query("发货 abc"))
        self.assertEqual(len(query["indices"]), 4)  # 发, 货, 发货, abc
        self.assertTrue(set(query["indices"]).issubset(document["indices"]))
        self.assertEqual(query["indices"], sorted(set(query["indices"])))
        self.assertEqual(sparse_query("?!"), {"indices": [], "values": []})

    def test_repeat_saturation(self):
        self.assertEqual(sparse_query("item item"), sparse_query("item"))
        self.assertLess(sparse("item " * 100)["values"][0], 2.2)

    def test_corrupt_download_does_not_publish_weights(self):
        with TemporaryDirectory() as path, patch("scripts.fetch_model.MODEL_DIR", Path(path)):
            self.assertFalse(Encoder().load())
            with patch("scripts.fetch_model.urlopen", return_value=BytesIO(b"bad data")):
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    fetch_model()
            self.assertEqual(list(Path(path).iterdir()), [])

    def test_chinese_retrieval_if_cached(self):
        if not model_ready():
            self.skipTest("BGE weights not cached")
        encoder = Encoder()
        self.assertTrue(encoder.load())
        question = encoder.encode(["购买的商品不合适，想把钱拿回来怎么办？"], query=True)[0]
        relevant, unrelated = encoder.encode([
            "售后政策：收到货物七天内，支持无理由退货退款。",
            "番茄炒蛋需要准备新鲜的西红柿和鸡蛋。",
        ])
        self.assertEqual(len(question), encoder.dimension)
        self.assertAlmostEqual(math.hypot(*question), 1, places=5)
        self.assertLess(math.dist(question, relevant), math.dist(question, unrelated))
