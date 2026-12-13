"""Text-layer extractor: web / PDF / MD / TXT / HTML. Optional deps degrade."""
from __future__ import annotations

import re
from pathlib import Path


class SkipSource(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _strip_html(s: str) -> str:
    s = re.sub(r"(?is)<(script|style).*?</\1>", " ", s)
    s = re.sub(r"(?s)<[^>]+>", " ", s)
    return re.sub(r"[ \t\r\f\v]+", " ", s)


def extract_source(source) -> dict:
    src = str(source)
    if src.startswith(("http://", "https://")):
        try:
            import httpx  # noqa: F401
        except Exception:
            raise SkipSource("url: httpx not installed")
        try:
            r = httpx.get(src, timeout=15, follow_redirects=True)
            r.raise_for_status()
            text = r.text
        except Exception as e:  # noqa: BLE001
            raise SkipSource(f"url fetch failed: {e}")
        return {"uri": src, "locator": "web", "text": _strip_html(text),
                "extractor": "text-web", "evidence": "proposed"}

    p = Path(src)
    if not p.exists():
        raise SkipSource(f"not found: {src}")
    suf = p.suffix.lower()
    if suf in (".md", ".txt", ".html", ".htm"):
        text = p.read_text(encoding="utf-8", errors="replace")
        if suf in (".html", ".htm"):
            text = _strip_html(text)
        return {"uri": str(p), "locator": "document", "text": text,
                "extractor": "text", "evidence": "proposed"}
    if suf == ".pdf":
        try:
            from pypdf import PdfReader
        except Exception:
            raise SkipSource("pdf: pypdf not installed")
        try:
            reader = PdfReader(str(p))
            text = "\n\n".join((pg.extract_text() or "") for pg in reader.pages)
            return {"uri": str(p), "locator": f"pages 1-{len(reader.pages)}",
                    "text": text, "extractor": "pdf", "evidence": "proposed"}
        except Exception as e:  # noqa: BLE001
            raise SkipSource(f"pdf parse failed: {e}")
    raise SkipSource(f"unsupported: {suf}")
