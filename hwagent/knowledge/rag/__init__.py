"""RAG text layer: ingest -> chunk -> provenance store -> BM25 search.

Everything ingested is `evidence: proposed`. Heavy deps (pypdf/httpx/jieba) are
optional; missing ones degrade gracefully and are reported as skips.
"""
from __future__ import annotations

from pathlib import Path

from .chunk import chunk_text, content_hash
from .extract.text import SkipSource, extract_source
from .search import search
from .store import RagStore


def _expand(sources) -> list[str]:
    out: list[str] = []
    for s in sources:
        p = Path(s)
        if p.is_dir():
            for f in sorted(p.rglob("*")):
                if f.suffix.lower() in (".md", ".txt", ".html", ".htm", ".pdf"):
                    out.append(str(f))
        else:
            out.append(str(s))
    return out


def learn_sources(sources, store_dir) -> dict:
    store = RagStore(store_dir)
    report = {"ingested": 0, "skipped": [], "duplicates": 0, "chunks": 0, "sources": []}
    for src in _expand(sources):
        try:
            meta = extract_source(src)
        except SkipSource as e:
            report["skipped"].append({"uri": src, "reason": e.reason})
            continue
        chunks = chunk_text(meta["text"])
        res = store.add_source(meta, chunks)
        report["ingested"] += 1
        report["chunks"] += res["added"]
        report["duplicates"] += res["duplicates"]
        report["sources"].append({"uri": meta["uri"], "chunks": res["added"], "extractor": meta["extractor"]})
    return report


__all__ = ["learn_sources", "search", "RagStore", "chunk_text", "content_hash", "extract_source", "SkipSource"]
