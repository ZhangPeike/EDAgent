"""Provenance-preserving jsonl store."""
from __future__ import annotations

import json
from pathlib import Path

from .chunk import content_hash


class RagStore:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "rag.jsonl"

    def _load(self) -> list:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def add_source(self, source_meta: dict, chunks: list, fetched_at: str = "2026-12-13") -> dict:
        existing = self._load()
        seen = {r["content_hash"] for r in existing}
        added = dup = 0
        rows = []
        for ch in chunks:
            h = content_hash(ch)
            if h in seen:
                dup += 1
                continue
            seen.add(h)
            rows.append({
                "uri": source_meta["uri"],
                "locator": source_meta.get("locator", ""),
                "text": ch,
                "content_hash": h,
                "fetched_at": fetched_at,
                "evidence": "proposed",
                "extractor": source_meta.get("extractor", "text"),
            })
            added += 1
        if rows:
            with open(self.path, "a", encoding="utf-8") as f:
                for r in rows:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
        return {"added": added, "duplicates": dup, "total": len(existing) + added}

    def rows(self) -> list:
        return self._load()

    def count(self) -> int:
        return len(self._load())
