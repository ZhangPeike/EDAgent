"""Ranked retrieval with citations (all `proposed`)."""
from __future__ import annotations

from .index import BM25, tokenize


def search(store, query: str, top: int = 5) -> list:
    rows = store.rows()
    if not rows:
        return []
    bm = BM25([r["text"] for r in rows])
    scores = bm.score(tokenize(query))
    order = sorted(range(len(rows)), key=lambda i: scores[i], reverse=True)
    out = []
    for i in order:
        if scores[i] <= 0:
            continue
        r = rows[i]
        out.append({
            "rank": len(out) + 1,
            "score": round(scores[i], 4),
            "text": r["text"],
            "citation": {
                "uri": r["uri"],
                "locator": r["locator"],
                "fetched_at": r["fetched_at"],
                "content_hash": r["content_hash"],
                "evidence": r.get("evidence", "proposed"),
            },
        })
        if len(out) >= top:
            break
    return out
