"""Chinese BGE embeddings and a model-independent sparse index for Qdrant."""

import re
import unicodedata
from collections import Counter
from zlib import crc32

from scripts.fetch_model import MODEL_DIR, model_ready


_HAN = r"\u3400-\u9fff\uf900-\ufaff"
_WORDS = re.compile(fr"([{_HAN}]+)|([^\W_{_HAN}]+)")


def _terms(text: str):
    for han, word in _WORDS.findall(unicodedata.normalize("NFKC", text).casefold()):
        if word:
            yield word
        else:
            # Keep individual characters for short queries, favor exact pairs.
            yield from han
            for i in range(len(han) - 1):
                yield han[i : i + 2]


def _sparse(text: str, query: bool) -> dict:
    counts = Counter(_terms(text))
    weights = Counter()
    for term, count in counts.items():
        # Qdrant applies IDF on the query side. Saturate repeated terms at index time.
        weight = 0.3 if len(term) == 1 else 1.0
        tf = 1.0 if query else 2.2 * count / (count + 1.2)
        weights[crc32(term.encode())] += weight * tf
    indices = sorted(weights)
    return {"indices": indices, "values": [weights[i] for i in indices]}


def sparse(text: str) -> dict:
    return _sparse(text, query=False)


def sparse_query(text: str) -> dict:
    return _sparse(text, query=True)


class Encoder:
    dimension = 512

    def __init__(self):
        self.session = None

    def load(self) -> bool:
        if self.session is not None:
            return True
        if not model_ready():
            return False

        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.tokenizer = Tokenizer.from_file(str(MODEL_DIR / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=512)
        self.tokenizer.enable_padding()
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        self.session = ort.InferenceSession(
            str(MODEL_DIR / "model_quantized.onnx"),
            sess_options=options,
            providers=["CPUExecutionProvider"],
        )
        return True

    def encode(self, texts: list[str], query: bool = False) -> list[list[float]]:
        if self.session is None:
            raise RuntimeError("BGE model is not loaded")
        import numpy as np

        prefix = "为这个句子生成表示以用于检索相关文章：" if query else ""
        vectors = []
        for start in range(0, len(texts), 8):
            tokens = self.tokenizer.encode_batch([prefix + t for t in texts[start : start + 8]])
            inputs = {
                "input_ids": np.array([t.ids for t in tokens], dtype=np.int64),
                "attention_mask": np.array([t.attention_mask for t in tokens], dtype=np.int64),
                "token_type_ids": np.array([t.type_ids for t in tokens], dtype=np.int64),
            }
            # BGE uses the CLS token, normalized for cosine similarity.
            cls = self.session.run(["last_hidden_state"], inputs)[0][:, 0, :]
            vectors.extend((cls / np.linalg.norm(cls, axis=1, keepdims=True)).tolist())
        return vectors
