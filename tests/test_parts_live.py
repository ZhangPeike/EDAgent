"""Task 2: live library query wrapper (fake adapter; no network)."""
from __future__ import annotations

import pytest

from hwagent.parts.live import LcedaLibQuery


class FakeAdapter:
    available = True

    def __init__(self):
        self.session = None
        self.calls = []

    def open_bare(self):
        self.session = "s1"
        return self.session

    def close(self, session):
        self.session = None

    def invoke(self, session, js, timeout_ms=120_000):
        self.calls.append(js)
        if "lib_Device.search" in js:
            return [
                {"uuid": "u1", "library_uuid": "lib1", "name": "STM32F103C8T6",
                 "symbol_name": "STM32F103C8T6", "symbol_uuid": "sym1",
                 "footprint_name": "LQFP-48", "footprint_uuid": "fp1",
                 "supplier_id": "C8734", "mpn": "STM32F103C8T6",
                 "package": "LQFP-48", "description": ""},
                {"uuid": "u2", "library_uuid": "lib1", "name": "Other",
                 "symbol_name": "Other", "symbol_uuid": "sym2",
                 "footprint_name": "LQFP-48", "footprint_uuid": "fp2",
                 "supplier_id": "", "mpn": "", "package": "LQFP-48",
                 "description": ""},
            ]
        if "getByLcscIds" in js:
            return {"uuid": "u1", "library_uuid": "lib1", "name": "STM32F103C8T6",
                    "symbol_name": "STM32F103C8T6", "symbol_uuid": "sym1",
                    "footprint_name": "LQFP-48", "footprint_uuid": "fp1",
                    "supplier_id": "C8734", "mpn": "STM32F103C8T6",
                    "package": "LQFP-48"}
        if "getGeometry" in js:
            return {"bbox": None, "pins": [{"x": 0, "y": 0, "side": 1}] * 48}
        return None


def test_search_returns_candidates_and_filters_package():
    a = FakeAdapter()
    q = LcedaLibQuery(a)
    q.open()
    rows = q.search("STM32F103C8T6")
    assert len(rows) == 2
    assert rows[0]["supplier_id"] == "C8734"
    assert "lib_Device.search" in a.calls[0]


def test_by_lcsc_and_pin_geometry():
    a = FakeAdapter()
    q = LcedaLibQuery(a)
    q.open()
    part = q.by_lcsc("C8734")
    assert part["mpn"] == "STM32F103C8T6"
    pins = q.pin_geometry("sym1", "lib1")
    assert len(pins) == 48


def test_requires_open():
    q = LcedaLibQuery(FakeAdapter())
    with pytest.raises(RuntimeError, match="会话未打开"):
        q.search("x")


def test_close_is_idempotent():
    a = FakeAdapter()
    q = LcedaLibQuery(a)
    q.open()
    q.close()
    q.close()
    assert a.session is None
