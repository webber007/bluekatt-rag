"""Exercise sparse fallback and real ONNX backfill in an isolated Qdrant collection."""

import os
import time
import unittest
from contextlib import closing
from unittest.mock import patch
from uuid import uuid4

import httpx

from app.library import Library
from scripts.fetch_model import model_ready


@unittest.skipUnless(os.getenv("RUN_INTEGRATION") == "1", "requires Qdrant and cached BGE")
class HybridTests(unittest.TestCase):
    def wait_for(self, library, status):
        deadline = time.monotonic() + 90
        while library.status in ("loading", "indexing") and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertEqual(library.status, status)

    def test_reopen_and_backfill(self):
        self.assertTrue(model_ready(), "Cache the BGE weights in MODEL_DIR before this test")
        url = os.environ["QDRANT_URL"].rstrip("/")
        collection = f"rag_hybrid_test_{uuid4().hex}"
        db = self.enterContext(httpx.Client(
            base_url=f"{url}/collections/{collection}", timeout=20, trust_env=False
        ))

        def count(*vectors):
            result = db.post("points/count", json={
                "exact": True, "filter": {"must": [{"has_vector": v} for v in vectors]}
            })
            return result.raise_for_status().json()["result"]["count"]

        def drop():
            response = db.delete(f"{url}/collections/{collection}")
            if response.status_code != 404:
                response.raise_for_status()

        self.addCleanup(drop)
        sections = [f"记录 {i} " + "weather observations " * 15 for i in range(75)]
        sections[0] = "天文台的启用日期是 2012 年。" * 24
        sections[-1] = "极光探测器的维修编号是 AURORA8842。" * 15
        text = "\n".join(sections)
        other = "天文台附近的公交车每天早上七点发车。"
        question = "极光探测器的维修编号"

        with closing(Library(url, collection)) as offline, \
             patch.object(offline.encoder, "load", return_value=False), \
             patch("app.library.fetch_model", side_effect=OSError("offline")):
            offline.start()
            self.wait_for(offline, "sparse")
            doc = offline.add("记录.txt", text, len(text.encode()))
            bus = offline.add("公交.txt", other, len(other.encode()))
            self.assertGreaterEqual(doc["chunks"], 70)
            self.assertEqual(count("sparse"), doc["chunks"] + 1)
            self.assertEqual(count("dense"), 0)
            self.assertIn("AURORA8842", offline.search(question, None)[0]["text"])

        with closing(Library(url, collection)) as online:
            online.start()
            self.wait_for(online, "ready")
            self.assertEqual(count("sparse", "dense"), doc["chunks"] + 1)
            self.assertCountEqual([d["id"] for d in online.list_documents()], [doc["id"], bus["id"]])
            duplicate = online.add("副本.txt", text, len(text.encode()))
            self.assertTrue(duplicate["duplicate"])
            self.assertEqual(duplicate["id"], doc["id"])

            self.assertIn("2012", online.search("天文台的启用日期", None)[0]["text"])
            self.assertIn("AURORA8842", online.search(question, None)[0]["text"])
            selected = online.search(question, [bus["id"]])
            self.assertEqual([s["text"] for s in selected], [other])
            overview = online.search("概括全文", [doc["id"]])
            self.assertEqual({s["document_id"] for s in overview}, {doc["id"]})
            self.assertTrue({1, doc["chunks"]} <= {s["chunk_index"] for s in overview})

            for query in ("Summarize the documents and cite your sources.", "Compare the documents.",
                          "Extract the key points from the documents in order of importance."):
                self.assertEqual(online.search(query, [doc["id"]]), overview)

            online.delete(doc["id"])
            self.assertEqual(count(), 1)
            with self.assertRaises(LookupError):
                online.search(question, [doc["id"]])
            online.delete(bus["id"])
            self.assertEqual(count(), 0)
            self.assertEqual(online.list_documents(), [])
