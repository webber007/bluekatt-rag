"""Prepare text uploads and notes, then split them into overlapping passages."""

import codecs
import re
import unicodedata


def clean_filename(name: str) -> str:
    name = unicodedata.normalize("NFC", (name or "").replace("\\", "/").split("/")[-1]).strip()
    stem, _, suffix = name.rpartition(".")
    if not stem.strip() or suffix.lower() not in {"txt", "md", "markdown"}:
        raise ValueError("请上传 .txt、.md 或 .markdown 文件")
    if len(name) > 255 or re.search(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", name):
        raise ValueError("文件名过长或包含特殊控制字符")
    return name


def prepare_note(text: str) -> tuple[str, str]:
    """Derive a display title without changing the Markdown in the indexed text."""
    if len(text) > 4000:
        raise ValueError("每条知识不能超过 4000 字")
    if re.search(r"[\x00-\x08\x0b\x0e-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", text):
        raise ValueError("知识内容含有特殊控制字符，请移除后重试")
    text = text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n").replace("\f", "\n").strip()
    if not text:
        raise ValueError("请输入要存入知识库的内容")
    title = " ".join(text.splitlines()[0].split())
    title = re.sub(r"^#{1,6} ", "", title)
    if len(title) > 24:
        title = title[:24] + "…"
    return "笔记 · " + title, text


def decode_txt(data: bytes) -> str:
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        encodings = ("utf-16",)
    elif data.startswith(codecs.BOM_UTF8):
        encodings = ("utf-8-sig",)
    else:
        encodings = ("utf-8", "gb18030")
    for encoding in encodings:
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValueError("无法识别文件编码，请另存为 UTF-8 后重试")

    if data.startswith(b"%PDF-") or re.search(r"[\x00-\x08\x0b\x0e-\x1f\x7f-\x9f]", text):
        raise ValueError("文件含有二进制数据，请上传纯文本或 Markdown 文档")
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\f", "\n").strip()
    if not text:
        raise ValueError("文件内容为空")
    return text


_BOUNDARIES = [re.compile(pattern) for pattern in (r"\n\n", r"\n", r"[。！？!?]|\.(?=\s)", r"\s")]


def split_text(text: str) -> list[str]:
    """Prefer natural boundaries in the last part of each 420-character window."""
    text = text.strip()
    chunks = []
    start = covered = 0
    while start < len(text):
        end = min(start + 420, len(text))
        if end < len(text):
            for boundary in _BOUNDARIES:
                cut = max((m.end() for m in boundary.finditer(text, start + 250, end)), default=0)
                if cut:
                    end = cut
                    break
        # A long run of whitespace must not produce a chunk of only old content.
        if text[covered:end].strip():
            chunks.append(text[start:end].strip())
        if end == len(text):
            break
        covered = end
        start = end - 60
    return chunks
