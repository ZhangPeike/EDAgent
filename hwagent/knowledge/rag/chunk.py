"""Chunking + content hashing."""
from __future__ import annotations

import hashlib
import re


def chunk_text(text: str, max_chars: int = 800) -> list[str]:
    paras = [p.strip() for p in re.split(r"\n\s*\n", text or "") if p.strip()]
    chunks: list[str] = []
    cur = ""
    for para in paras:
        if len(cur) + len(para) + 2 <= max_chars:
            cur = (cur + "\n\n" + para).strip()
        else:
            if cur:
                chunks.append(cur)
            if len(para) <= max_chars:
                cur = para
            else:
                for i in range(0, len(para), max_chars):
                    chunks.append(para[i:i + max_chars])
                cur = ""
    if cur:
        chunks.append(cur)
    return chunks


def content_hash(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()
