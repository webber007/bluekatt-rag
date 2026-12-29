"""Source files live on disk. The catalog stores their IDs, never the only copy of text."""
import hashlib
import json
import os
import re
import threading
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID, uuid4

from .legacy import legacy_documents, recover
from .textprep import clean_filename, decode_txt, prepare_note, split_text

MAX_BYTES = 5 * 1024 * 1024
ROOTS = {"note": "notes", "file": "knowledge"}
EXTENSIONS = (".txt", ".md", ".markdown")
INVALID = re.compile(r'[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069/\\:*?"<>|]')


class Conflict(ValueError):
    pass


def safe_name(value, limit=240):
    name = unicodedata.normalize("NFC", value.strip())
    if not name or name.startswith(".") or name.endswith(".") or INVALID.search(name):
        raise ValueError("名称不能为空、以点开头或包含路径与特殊字符")
    if len(name) > limit or len(name.encode()) > 245:
        raise ValueError("名称过长，请使用较短的名称")
    return name


def atomic_write(path, data):
    with NamedTemporaryFile(dir=path.parent, prefix=".writing-", delete=False) as tmp:
        temp = Path(tmp.name)
        try:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
            tmp.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat()


def public(doc):
    return {k: v for k, v in doc.items() if k not in ("storage", "fingerprint", "raw_hash")}


def folder(path):
    if path.is_symlink():
        raise ValueError("资料目录不能是符号链接")
    path.mkdir(exist_ok=True)
    return path


def read_file(path):
    if path.is_symlink() or not path.is_file():
        raise Conflict("原文件已移动或不可访问，请重建索引")
    with path.open("rb") as src:
        data = src.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("文件不能超过 5 MB")
    return data


class Catalog:
    def __init__(self, root, index):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.index = index
        self.lock = threading.RLock()
        self.manifest = folder(self.root / "config") / "catalog.json"
        self.libs = {"default": "默认知识库"}
        self.docs = {}

    def directory(self, kind, lib):
        if lib not in self.libs:
            raise LookupError("知识库不存在，请刷新页面")
        base = folder(self.root / ROOTS[kind])
        return folder(base / safe_name(self.libs[lib], 48))

    def path(self, doc):
        return self.directory(doc["kind"], doc["library_id"]) / safe_name(doc["storage"])

    def persist(self):
        catalog = {"version": 1, "libraries": self.libs, "documents": self.docs}
        atomic_write(self.manifest, json.dumps(catalog, ensure_ascii=False, indent=2).encode())

    def start(self, legacy_url=None):
        if self.manifest.is_symlink():
            raise ValueError("目录清单不能是符号链接")
        if not any((self.root / p).exists() for p in ROOTS.values()) and self.index.list_documents():
            raise ValueError("未找到已有知识库的源文件目录，请检查 data 挂载或恢复备份")
        if self.manifest.exists():
            data = json.loads(self.manifest.read_bytes())
            if data.get("version") != 1 or "default" not in data["libraries"]:
                raise ValueError("无法识别的知识库清单，请检查备份")
            self.libs, self.docs = data["libraries"], data["documents"]
            for key, doc in self.docs.items():
                if str(UUID(key)) != doc["id"]:
                    raise ValueError("文档清单 ID 无效")
                self.path(doc)
        elif legacy_url and not any((self.root / p).exists() for p in ROOTS.values()):
            rows = legacy_documents(legacy_url)
            if rows:
                backup = folder(self.root / "backups") / "legacy-passages.json"
                if not backup.exists():
                    atomic_write(backup, json.dumps(rows, ensure_ascii=False).encode())
                restored = [(group[0]["metadata"], *recover(group)) for group in rows]
                for meta, text, verified in restored:
                    title = meta["filename"]
                    kind = "note" if title.startswith("笔记 · ") and not title.lower().endswith(EXTENSIONS) else "file"
                    if kind == "file":
                        title = INVALID.sub("_", title).lstrip(".")
                        if not title.lower().endswith(EXTENSIONS):
                            title += ".txt"
                    doc = self.metadata("default", kind, title, text.encode(), text)
                    doc.update(id=meta["id"], recovered=True, verified=verified, created_at=meta["created_at"])
                    atomic_write(self.path(doc), text.encode())
                    self.docs[doc["id"]] = doc
                self.persist()
        self.rescan(force=False)

    def libraries(self):
        with self.lock:
            return [{"id": i, "name": n, "count": sum(d["library_id"] == i for d in self.docs.values())}
                    for i, n in self.libs.items()]

    def change_library(self, name, lib=None):
        name = safe_name(name, 48)
        with self.lock:
            if lib is not None and lib not in self.libs:
                raise LookupError("知识库不存在")
            if any(n.casefold() == name.casefold() and i != lib for i, n in self.libs.items()):
                raise Conflict("已有同名知识库")
            key = lib or str(uuid4())
            old = self.libs.get(key)
            changes = []
            if old != name:
                try:
                    for kind, base in ROOTS.items():
                        target = folder(self.root / base) / name
                        source = self.directory(kind, key) if old else None
                        if target.is_symlink() or (target.exists() and not (source and target.samefile(source))):
                            raise Conflict("磁盘已有同名目录，请先重建索引")
                        if source:
                            source.rename(target)
                        else:
                            target.mkdir()
                        changes.append((source, target))
                    self.libs[key] = name
                    self.persist()
                except Exception:
                    if old:
                        self.libs[key] = old
                    else:
                        self.libs.pop(key, None)
                    for source, target in reversed(changes):
                        if source:
                            target.rename(source)
                        else:
                            target.rmdir()
                    raise
            return next(item for item in self.libraries() if item["id"] == key)

    def remove_library(self, lib):
        with self.lock:
            if lib == "default":
                raise Conflict("默认知识库不能删除")
            if any(d["library_id"] == lib for d in self.docs.values()):
                raise Conflict("请先移动或删除库中的内容")
            paths = [self.directory(k, lib) for k in ROOTS]
            if any(any(p.iterdir()) for p in paths):
                raise Conflict("目录中仍有文件，请先检查本地目录")
            name = self.libs.pop(lib)
            try:
                for p in paths:
                    p.rmdir()
                self.persist()
            except Exception:
                self.libs[lib] = name
                for p in paths:
                    folder(p)
                raise

    def list(self, lib="default"):
        with self.lock:
            if lib not in self.libs:
                raise LookupError("知识库不存在，请刷新页面")
            docs = [public(d) for d in self.docs.values() if d["library_id"] == lib]
            return sorted(docs, key=lambda d: d["updated_at"], reverse=True)

    def search(self, question, ids, lib):
        with self.lock:
            libs = lib if isinstance(lib, list) else [lib]
            allowed = [d["id"] for key in libs for d in self.list(key)]
            if ids is not None and not set(ids).issubset(allowed):
                raise LookupError("所选文档已删除或不属于当前知识库")
            return self.index.search(question, allowed if ids is None else ids)

    def source(self, doc_id):
        with self.lock:
            if doc_id not in self.docs:
                raise LookupError("文档不存在")
            doc = self.docs[doc_id]
            raw = read_file(self.path(doc))
            if digest(raw) != doc["raw_hash"]:
                raise Conflict("本地文件已发生变化，请先重建索引")
            return doc, raw

    def metadata(self, lib, kind, title, raw, text, old=None, storage=None):
        directory = self.directory(kind, lib)
        if not storage:
            if kind == "file":
                storage = clean_filename(safe_name(title))
            else:
                stem = INVALID.sub("_", title.removeprefix("笔记 · ")).strip(" .") or "笔记"
                storage = safe_name(stem + ".md")
            original = Path(storage)
            number = 1
            while (directory / storage).exists() or (directory / storage).is_symlink():
                if old and old["storage"] == storage and old["library_id"] == lib:
                    break
                if old:
                    raise Conflict("目标知识库已有同名文件，请修改名称")
                number += 1
                storage = safe_name(f"{original.stem} ({number}){original.suffix}")
            if kind == "file":
                title = storage
        stamp = now()
        raw_hash = digest(raw)
        revision = digest(json.dumps([raw_hash, lib, title, storage]).encode())
        return {**(old or {}), "id": old["id"] if old else str(uuid4()), "library_id": lib,
                "filename": title, "storage": storage, "kind": kind, "revision": revision,
                "fingerprint": digest(text.encode()), "raw_hash": raw_hash, "size": len(raw),
                "chunks": len(split_text(text)), "created_at": old["created_at"] if old else stamp,
                "updated_at": old["updated_at"] if old and old["revision"] == revision else stamp,
                "recovered": bool(old and old.get("recovered"))}

    def duplicate(self, lib, text, exclude=None):
        checksum = digest(text.encode())
        return next((d for d in self.docs.values() if d["id"] != exclude
                     and d["library_id"] == lib and d["fingerprint"] == checksum), None)

    def add(self, lib, kind, title, raw, text):
        with self.lock:
            same = self.duplicate(lib, text)
            if same:
                self.source(same["id"])
                return {**public(same), "duplicate": True}
            doc = self.metadata(lib, kind, title, raw, text)
            self.commit(None, None, doc, raw)
            return {**public(doc), "duplicate": False}

    def edit(self, doc_id, title, text, lib, revision):
        with self.lock:
            old, original = self.source(doc_id)
            if old["revision"] != revision:
                raise Conflict("文档已被修改，请重新打开后编辑")
            title = title.strip()
            if old["kind"] == "note":
                if not title or len(title) > 60 or re.search(r"[\x00-\x1f\u202a-\u202e\u2066-\u2069]", title):
                    raise ValueError("笔记标题须为 1 至 60 字的单行文本")
                _, text = prepare_note(text)
            else:
                title = clean_filename(safe_name(title))
                if len(text.encode()) > MAX_BYTES:
                    raise ValueError("文件不能超过 5 MB")
                text = decode_txt(text.encode())
            if self.duplicate(lib, text, doc_id):
                raise Conflict("目标知识库已有相同内容")
            raw = original if decode_txt(original) == text else text.encode()
            same_path = title == old["filename"] and lib == old["library_id"]
            doc = self.metadata(lib, old["kind"], title, raw, text, old,
                                old["storage"] if same_path else None)
            if doc["revision"] != revision:
                self.commit(old, original, doc, raw)
            return public(doc)

    def delete(self, doc_id, revision=None):
        with self.lock:
            old, raw = self.source(doc_id)
            if revision is not None and old["revision"] != revision:
                raise Conflict("该条目已被修改或移动，请刷新后确认删除")
            self.commit(old, raw, None, None)

    def commit(self, old, original, new, data):
        """Serialize mutations and compensate on disk or index failure."""
        before = self.path(old) if old else None
        after = self.path(new) if new else None
        doc_id = (old or new)["id"]
        try:
            if new:
                atomic_write(after, data)
                self.index.index_document(public(new), decode_txt(data))
                self.docs[doc_id] = new
            else:
                self.index.delete(doc_id)
                self.docs.pop(doc_id)
            if before and before != after:
                before.unlink()
            self.persist()
        except Exception:
            if old:
                self.docs[doc_id] = old
                atomic_write(before, original)
            else:
                self.docs.pop(doc_id, None)
            if after and after != before:
                after.unlink(missing_ok=True)
            if old:
                self.index.index_document(public(old), decode_txt(original))
            else:
                self.index.delete(doc_id)
            raise

    def rescan(self, force=True):
        """Read only flat, regular files. Never follow a link into unrelated host data."""
        with self.lock:
            known = {(d["library_id"], d["kind"], d["storage"]): d for d in self.docs.values()}
            found = {}
            warnings = []
            by_name = {n.casefold(): lib for lib, n in self.libs.items()}
            for kind, base in ROOTS.items():
                parent = folder(self.root / base)
                for path in sorted(parent.iterdir()):
                    if path.name.startswith(".") or path.is_symlink() or not path.is_dir():
                        continue
                    try:
                        name = safe_name(path.name, 48)
                    except ValueError as exc:
                        warnings.append(f"{path.name} · {exc}")
                        continue
                    if name.casefold() not in by_name:
                        lib = str(uuid4())
                        self.libs[lib] = name
                        by_name[name.casefold()] = lib

            for lib in self.libs:
                for kind in ROOTS:
                    directory = self.directory(kind, lib)
                    for path in sorted(directory.iterdir()):
                        if (path.name.startswith(".") or path.is_symlink() or not path.is_file()
                                or not path.name.lower().endswith(EXTENSIONS)):
                            continue
                        try:
                            name = safe_name(path.name)
                            old = known.get((lib, kind, name))
                            raw = read_file(path)
                            text = decode_txt(raw)
                            title = name
                            if kind == "note":
                                automatic, text = prepare_note(text)
                                title = old["filename"] if old else automatic
                            if old and old["raw_hash"] == digest(raw):
                                doc = old
                            else:
                                doc = self.metadata(lib, kind, title, raw, text, old, name)
                            found[doc["id"]] = doc
                        except ValueError as exc:
                            warnings.append(f"{path.name} · {exc}")
            # An explicit rescan reports invalid input before changing any index.
            if warnings and force:
                raise ValueError("请修复后重试：" + warnings[0])
            self.warnings = warnings
            indexed = {d["id"]: d for d in self.index.list_documents()}
            for key, doc in found.items():
                if force or indexed.get(key, {}).get("revision") != doc["revision"]:
                    raw = read_file(self.path(doc))
                    if digest(raw) != doc["raw_hash"]:
                        raise Conflict("扫描时文件发生变化，请重试")
                    self.index.index_document(public(doc), decode_txt(raw))
            for key in indexed.keys() - found.keys():
                self.index.delete(key)
            self.docs = found
            self.persist()
            return {"indexed": len(found)}
