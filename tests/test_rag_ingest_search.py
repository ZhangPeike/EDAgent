from conftest import FIX
from hwagent.knowledge import rag


def test_ingest_and_search(tmp_path):
    store_dir = tmp_path / "store"
    rep = rag.learn_sources([str(FIX / "rag")], store_dir)
    assert rep["ingested"] >= 2  # sample.md + sample.txt
    assert rep["chunks"] >= 1

    store = rag.RagStore(store_dir)
    rows = store.rows()
    assert rows
    assert all(r["evidence"] == "proposed" for r in rows)
    assert all(r.get("content_hash") for r in rows)

    hits = rag.search(store, "555 定时", top=3)
    assert hits
    assert all(h["citation"]["evidence"] == "proposed" for h in hits)
    assert all(h["citation"]["uri"] for h in hits)


def test_missing_source_is_skipped(tmp_path):
    rep = rag.learn_sources(["/nonexistent/does_not_exist.pdf"], tmp_path / "s")
    assert rep["ingested"] == 0
    assert rep["skipped"]


def test_pdf_ingest(tmp_path):
    import pytest

    pytest.importorskip("pypdf")
    store_dir = tmp_path / "pdfstore"
    rep = rag.learn_sources([str(FIX / "rag/adis_note_en.pdf")], store_dir)
    assert rep["ingested"] == 1
    assert rep["sources"][0]["extractor"] == "pdf"
    store = rag.RagStore(store_dir)
    rows = store.rows()
    assert rows and all(r["evidence"] == "proposed" for r in rows)
    hits = rag.search(store, "SCLK ADIS16470", top=3)
    assert hits and hits[0]["citation"]["uri"].endswith(".pdf")


def test_chinese_pdf_ingest(tmp_path):
    import pytest

    pytest.importorskip("pypdf")
    store_dir = tmp_path / "zhstore"
    rep = rag.learn_sources([str(FIX / "rag/555_timer_note_zh.pdf")], store_dir)
    assert rep["ingested"] == 1
    store = rag.RagStore(store_dir)
    assert any("定时" in r["text"] for r in store.rows())
    hits = rag.search(store, "去耦 电容", top=3)
    assert hits and hits[0]["citation"]["uri"].endswith(".pdf")
