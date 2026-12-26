"""Rebuildable Qdrant index shared by the local libraries."""

import hashlib
import logging
import re
import threading
from datetime import datetime, timezone
from uuid import UUID, uuid5

import httpx

from scripts.fetch_model import fetch_model
from .embedding import Encoder, sparse, sparse_query
from .textprep import split_text

log = logging.getLogger("uvicorn.error")
FIELDS = ["document_id", "filename", "chunk_index", "text"]


def point_id(doc_id: str, index: int) -> str:
    return str(uuid5(UUID(doc_id), str(index)))


def scope(ids: list[str]) -> dict:
    return {"must": [{"key": "document_id", "match": {"any": ids}}]}


class Library:
    def __init__(self, url: str, collection: str):
        self.db = httpx.Client(base_url=f"{url.rstrip('/')}/collections/{collection}/",
                               timeout=45, trust_env=False)
        self.encoder = Encoder()
        self.status = "loading"
        self._mutate = threading.RLock()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._worker = threading.Thread(target=self._background, daemon=True)

    def start(self):
        if not self.db.get("exists").raise_for_status().json()["result"]["exists"]:
            self.db.put(str(self.db.base_url).rstrip("/"), json={
                "vectors": {"dense": {"size": self.encoder.dimension, "distance": "Cosine"}},
                "sparse_vectors": {"sparse": {"modifier": "idf"}},
            }).raise_for_status()
        self._worker.start()

    def close(self):
        self._stop.set()
        self._wake.set()
        self._worker.join(timeout=4)
        self.db.close()

    def _points(self, path: str, **data):
        return self.db.post("points" + path, json=data).raise_for_status().json()["result"]

    def _background(self):
        # Keyword retrieval stays available during model downloads and bulk indexing.
        while not self._stop.is_set():
            try:
                if not self.encoder.load():
                    fetch_model()
                    if not self.encoder.load():
                        raise RuntimeError("Model could not be loaded")
                self._wake.clear()
                self.status = "indexing"
                self._backfill()
                self.status = "ready"
                self._wake.wait()
            except Exception as exc:
                if self._stop.is_set():
                    return
                self.status = "sparse"
                log.warning("Semantic index unavailable (%s), retry in 60s", type(exc).__name__)
                self._stop.wait(60)

    def _backfill(self):
        offset = None
        while not self._stop.is_set():
            page = self._points("/scroll", filter={"must_not": [{"has_vector": "dense"}]},
                                with_payload=["text"], limit=16, offset=offset)
            points = page["points"]
            if points:
                embeddings = self.encoder.encode([p["payload"]["text"] for p in points])
                # Encoding is slow. A concurrent edit may have replaced these exact IDs.
                if self._stop.is_set():
                    return
                with self._mutate:
                    current = self._points("", ids=[p["id"] for p in points], with_payload=["text"])
                    texts = {p["id"]: p["payload"]["text"] for p in current}
                    updates = [{"id": p["id"], "vector": {"dense": v}}
                               for p, v in zip(points, embeddings)
                               if texts.get(p["id"]) == p["payload"]["text"]]
                    if updates:
                        self.db.put("points/vectors?wait=true", json={"points": updates}).raise_for_status()
            offset = page["next_page_offset"]
            if offset is None:
                return

    def list_documents(self) -> list[dict]:
        documents = []
        offset = None
        while True:
            page = self._points("/scroll", limit=100, offset=offset, with_payload=["metadata"],
                                filter={"must": [{"key": "chunk_index", "match": {"value": 1}}]})
            documents.extend(p["payload"]["metadata"] for p in page["points"])
            offset = page["next_page_offset"]
            if offset is None:
                return sorted(documents, key=lambda d: d["created_at"], reverse=True)

    def add(self, filename: str, text: str, size: int) -> dict:
        doc_id = str(UUID(bytes=hashlib.sha256(text.encode()).digest()[:16]))
        with self._mutate:
            existing = self._points("", ids=[point_id(doc_id, 1)], with_payload=["metadata"])
            if existing:
                return {**existing[0]["payload"]["metadata"], "duplicate": True}

            chunks = split_text(text)
            meta = {"id": doc_id, "filename": filename, "size": size, "chunks": len(chunks),
                    "created_at": datetime.now(timezone.utc).isoformat()}
            self.index_document(meta, text)
            return {**meta, "duplicate": False}

    def index_document(self, meta: dict, text: str):
        doc_id, filename = meta["id"], meta["filename"]
        chunks = split_text(text)
        with self._mutate:
            # A shorter edit must not leave stale tail passages.
            self.delete(doc_id)
            # Publish chunk 1 (the document listing) last. Searches only use listed IDs.
            try:
                for end in range(len(chunks), 0, -64):
                    points = []
                    for index in range(max(1, end - 63), end + 1):
                        chunk = chunks[index - 1]
                        payload = {"document_id": doc_id, "filename": filename,
                                   "chunk_index": index, "text": chunk}
                        if index == 1:
                            payload["metadata"] = meta
                        points.append({"id": point_id(doc_id, index), "payload": payload,
                                       "vector": {"sparse": sparse(chunk)}})
                    self.db.put("points?wait=true", json={"points": points}).raise_for_status()
            except httpx.HTTPError:
                self._points("/delete?wait=true", filter=scope([doc_id]))
                raise
            self._wake.set()

    def delete(self, doc_id: str):
        with self._mutate:
            self._points("/delete?wait=true", filter=scope([doc_id]))

    def _overview(self, documents: list[dict]) -> list[dict]:
        """Sample across the entire document for broad questions with few keywords."""
        per_doc = max(1, 16 // len(documents))
        ids = []
        for doc in documents[:16]:
            n = min(doc["chunks"], per_doc)
            for i in range(n):
                index = 1 + round(i * (doc["chunks"] - 1) / max(1, n - 1))
                ids.append(point_id(doc["id"], index))
        points = self._points("", ids=ids, with_payload=FIELDS)
        return [p["payload"] for p in points]

    def search(self, question: str, document_ids: list[str] | None) -> list[dict]:
        if document_ids == []:
            return []
        docs = self.list_documents()
        if document_ids is not None:
            docs = [d for d in docs if d["id"] in document_ids]
            if len(docs) != len(set(document_ids)):
                raise LookupError("所选文档已删除，请重新选择。")
        if not docs:
            return []
        current = question.split("\n", 1)[0]
        if re.search(r"整理.{0,16}(最近|近期).{0,12}(笔记|知识|记录)|"
                     r"\b(?:summari[sz]e|review|organize)\b.{0,14}\brecent\b.{0,12}\bnotes?\b", current, re.I):
            docs.sort(key=lambda d: d.get("updated_at", d["created_at"]), reverse=True)
            return self._overview(docs)
        # A prior question appended for context must not turn a follow-up into another overview.
        if re.search(r"总结(一下)?(这些|这份|全部|所有|所选)?文档|提取(文档)?要点|对比文档|概括全文|"
                     r"\b(?:summari[sz]e|compare|extract the key points from) (?:the |these |all )?documents?\b",
                     current, re.I):
            return self._overview(docs)

        where = scope([d["id"] for d in docs])
        terms = sparse_query(question)
        searches = []
        if terms["indices"]:
            searches.append({"query": terms, "using": "sparse"})
        if self.status in ("indexing", "ready"):
            searches.append({"query": self.encoder.encode([question], query=True)[0],
                             "using": "dense"})
        if not searches:
            return self._overview(docs)
        if len(searches) == 2:
            params = {"prefetch": [dict(s, limit=20, filter=where) for s in searches],
                      "query": {"fusion": "rrf"}}
        else:
            params = {**searches[0], "filter": where}
        hits = self._points("/query", **params, limit=6, with_payload=FIELDS)["points"]
        return [p["payload"] for p in hits] or self._overview(docs)
