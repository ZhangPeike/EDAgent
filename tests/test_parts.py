import json
from pathlib import Path

import pytest

from hwagent.circuits.base import PartReq
from hwagent.errors import DesignError
from hwagent.parts.catalog import Catalog
from hwagent.parts.selector import select

CAT = Path(__file__).resolve().parents[1] / "hardware-knowledge/parts/catalog.json"


def test_catalog_loads_and_finds():
    c = Catalog.load(CAT)
    assert c.get("tlc555_soic8")["lcsc"] == "C7707"
    assert c.by_lcsc("C2977777")["mpn"] == "CH340N"
    assert any(x["lcsc"] == "C5162234" for x in c.search("RGB"))


def test_selection_is_deterministic():
    c = Catalog.load(CAT)
    reqs = [PartReq("U1", "tlc555_soic8", "ic"),
            PartReq("R1", "res_100k_0805", "resistor")]
    s1 = select(reqs, c)
    s2 = select(reqs, c)
    assert list(s1.parts) == list(s2.parts)
    assert s1.parts["U1"].part["lcsc"] == "C7707"
    assert s1.parts["U1"].alternatives == []


def test_unknown_key_is_design_error():
    c = Catalog.load(CAT)
    with pytest.raises(DesignError):
        select([PartReq("U9", "no_such_part", "ic")], c)


def test_catalog_rejects_bad_lcsc(tmp_path):
    bad = tmp_path / "cat.json"
    bad.write_text(json.dumps({"schema_version": 1, "entries": {
        "x": {"key": "x", "lcsc": "BAD", "kind": "ic", "package": "X",
              "price_cny": 1, "price_source": "estimate",
              "source": "test", "verified_at": "2026-12-13"}}}))
    with pytest.raises(DesignError):
        Catalog.load(bad)


def test_iter_files_skips_only_catalog(tmp_path):
    from hwagent.knowledge.loader import iter_files
    (tmp_path / "parts").mkdir()
    (tmp_path / "parts" / "catalog.json").write_text("{}")
    (tmp_path / "boards").mkdir()
    (tmp_path / "boards" / "parts").mkdir()
    (tmp_path / "boards" / "parts" / "rule.json").write_text("{}")
    rels = {f.relative_to(tmp_path).as_posix() for f in iter_files([tmp_path])}
    assert "parts/catalog.json" not in rels
    assert "boards/parts/rule.json" in rels


def test_live_refresh_writes_cache(tmp_path):
    from hwagent.parts.live import refresh_cache

    class FakeAdapter:
        def lib_get_by_lcsc(self, lcsc):
            return {"lcsc": lcsc, "mpn": "TLC555QDRG4", "price_cny": 1.6}

    cache = tmp_path / "parts_cache.json"
    out = refresh_cache(FakeAdapter(), ["C7707"], cache)
    assert out["results"]["C7707"]["mpn"] == "TLC555QDRG4"
    assert json.loads(cache.read_text())["results"]["C7707"]["lcsc"] == "C7707"
