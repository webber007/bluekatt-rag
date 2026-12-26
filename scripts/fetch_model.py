"""Fetch pinned ONNX weights without loading remote Python code."""

import hashlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen


MODEL_DIR = Path(os.getenv("MODEL_DIR", "/models"))
REVISION = "75c43b069aac4d136ba6bc1122f995fedcfd2781"
FILES = {
    "tokenizer.json": "48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26",
    "onnx/model_quantized.onnx": "15b717c382bcb518ba457b93ea6850ede7f4f1cd8937454aa06972366cd19bcc",
}


def _valid(path: Path, digest: str) -> bool:
    if not path.is_file():
        return False
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest() == digest


def model_ready() -> bool:
    return all(_valid(MODEL_DIR / Path(name).name, digest) for name, digest in FILES.items())


def fetch_model() -> None:
    endpoint = os.getenv("HF_ENDPOINT", "https://huggingface.co").rstrip("/")
    url = f"{endpoint}/Xenova/bge-small-zh-v1.5/resolve/{REVISION}"
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    for name, digest in FILES.items():
        dest = MODEL_DIR / Path(name).name
        if _valid(dest, digest):
            continue
        with TemporaryDirectory(dir=MODEL_DIR) as temp:
            part = Path(temp) / dest.name
            with urlopen(f"{url}/{name}", timeout=25) as response, part.open("wb") as out:
                while block := response.read(256 * 1024):
                    out.write(block)
                    if out.tell() > 25_000_000:
                        raise ValueError(f"Unexpected model file size: {name}")
            if not _valid(part, digest):
                raise ValueError(f"Model file failed SHA-256 verification: {name}")
            part.replace(dest)


if __name__ == "__main__":
    fetch_model()
