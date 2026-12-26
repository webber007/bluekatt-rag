"""Read the original collection without modifying it. Only normalized text survived."""
import hashlib
from uuid import UUID

import httpx


def legacy_documents(url: str):
    with httpx.Client(base_url=url.rstrip("/") + "/collections/txt_bge_v1/",
                      timeout=60, trust_env=False) as client:
        if not client.get("exists").raise_for_status().json()["result"]["exists"]:
            return []
        groups = {}
        offset = None
        while True:
            page = client.post("points/scroll", json={
                "limit": 100, "offset": offset, "with_payload": True, "with_vector": False,
            }).raise_for_status().json()["result"]
            for point in page["points"]:
                row = point["payload"]
                groups.setdefault(row["document_id"], []).append(row)
            offset = page["next_page_offset"]
            if offset is None:
                break
    return [sorted(group, key=lambda x: x["chunk_index"]) for group in groups.values()]


def recover(rows: list[dict]) -> tuple[str, bool]:
    original = rows[0].get("metadata")
    if not original or [r["chunk_index"] for r in rows] != list(range(1, original["chunks"] + 1)):
        raise ValueError("旧索引片段缺失，已保留原集合，请核对后重试")
    text = rows[0]["text"]
    for row in rows[1:]:
        # Split windows overlapped by 60 characters before trimming whitespace.
        fragment = row["text"]
        overlap = next((n for n in range(min(60, len(fragment)), 0, -1)
                        if text.endswith(fragment[:n])), 0)
        text += fragment[overlap:] if overlap else "\n" + fragment
    checksum = str(UUID(bytes=hashlib.sha256(text.encode()).digest()[:16]))
    return text, checksum == original["id"]
