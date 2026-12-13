"""Offline regressions for the targeted EDA revision patch.

The live editor verdicts live in ``tests/test_eda_e2e.py``; these tests pin the
deterministic parts: only changed pins are removed, new parts are placed in
free space, and a patch failure is reported as a failure (never a fake pass).
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from hwagent.config import Config
from hwagent.eda.base import EdaError
from hwagent.eda.revise import (A4_H, A4_W, SYM_MARGIN, _box, _overlap,
                                _p2_start_index, _place_added_pcb,
                                _place_added_symbols, _usb_keepouts,
                                patch_eda)
from hwagent.parts.catalog import Catalog
from hwagent.pcbgen.placer import place
from hwagent.pcbgen.sizes import package_size_mil
from hwagent.pipeline import create
from hwagent.revise import _add_button, _add_rgb, revise

ROOT = Path(__file__).resolve().parents[1]
CFG = Config(parts_catalog=str(ROOT / "hardware-knowledge/parts/catalog.json"),
             rules_dir=str(ROOT / "hardware-knowledge/interfaces"))


class FakeEda:
    def __init__(self, session: str = "s1"):
        self.session = session


class FakePatchAdapter:
    """Dispatch canned editor replies by JS marker and record the jobs."""

    available = True

    def __init__(self):
        self.jobs: list[dict] = []
        self.invokes: list[str] = []

    @staticmethod
    def _job(js: str) -> dict:
        return json.loads(js.split("const JOB = ", 1)[1].split(";\n", 1)[0])

    def invoke(self, session, js, timeout_ms=120_000):
        self.invokes.append(js)
        if "sch_SourcePrimitiveComponent.add" in js:
            job = self._job(js)
            self.jobs.append({"kind": "schematic", **job})
            mapped = []
            for c in job["changed"]:
                mapped.append({"ref": c["ref"], "pin": c["pin"],
                               "net": c["net"], "componentId": c["componentId"],
                               "wireId": "w-changed", "labelId": "l-changed",
                               "page": "P1"})
            for p in job["add"]:
                for pin, net in p["pins"].items():
                    mapped.append({"ref": p["ref"], "pin": pin, "net": net,
                                   "componentId": "c-" + p["ref"],
                                   "wireId": "w-new", "labelId": "l-new",
                                   "page": "P2"})
            return {"removed": len(job["remove"]), "added": len(job["add"]),
                    "errors": [], "map": mapped,
                    "basePage": "P1", "addedPage": "P2" if job["add"] else None}
        if "pcb_PrimitiveComponent.create" in js:
            job = self._job(js)
            self.jobs.append({"kind": "pcb", **job})
            pads = []
            for p in job["parts"]:
                for pin, net in p["pins"].items():
                    pads.append({"ref": p["ref"], "pin": pin,
                                 "x": p["x"], "y": p["y"],
                                 "shape": ["RECT", 40, 40], "net": net,
                                 "layer": 1})
            return {"added": len(job["parts"]), "pads": pads, "errors": []}
        if "startAutoRouting" in js:
            job = self._job(js)
            self.jobs.append({"kind": "autoroute", **job})
            return {"state": "completed", "rats": [], "errors": [],
                    "createdKeepouts": len(job.get("keepouts") or [])}
        if "getAllPinsByPrimitiveId" in js:
            # The 555 board carries a USB-C connector, so the full pad map
            # must include its pads or the fail-closed keepout rebuild rejects
            # the run. Two pads give the body rectangle a positive extent.
            return {"pads": _USB_PADS, "errors": []}
        return {}


class FakeReviseAdapter:
    """Enough editor surface for a full ``revise()`` round-trip (no export)."""

    available = True

    def __init__(self, board: dict):
        self.board = board
        self.session = "s1"
        self.jobs: list[str] = []

    def open(self, path):
        return self.session

    def close(self, session):
        pass

    @staticmethod
    def _job(js: str) -> dict:
        return json.loads(js.split("const JOB = ", 1)[1].split(";\n", 1)[0])

    def _pads(self) -> dict:
        pads: dict[str, dict[str, str]] = {}
        for net, members in (self.board.get("nets") or {}).items():
            for member in members:
                ref, sep, pin = str(member).partition(".")
                if sep and pin:
                    pads.setdefault(ref, {})[pin] = net
        return pads

    def invoke(self, session, js, timeout_ms=120_000):
        if "lib_Device.getByLcscIds" in js:
            ids = json.loads(js.split("const ids = ", 1)[1].split(";\n", 1)[0])
            return {i: {"lcsc": i, "mpn": i, "library_uuid": "lib-" + i,
                        "symbol_name": "sym-" + i, "symbol_uuid": "su-" + i,
                        "footprint_name": "fp-" + i, "footprint_uuid": "fu-" + i,
                        "device_uuid": "dev-" + i,
                        "align_x": 0, "align_y": 0} for i in ids}
        if "sch_SourcePrimitiveComponent.add" in js:
            job = self._job(js)
            self.jobs.append("schematic")
            mapped = []
            for c in job["changed"]:
                mapped.append({"ref": c["ref"], "pin": c["pin"],
                               "net": c["net"], "componentId": c["componentId"],
                               "wireId": "w-changed", "labelId": "l-changed",
                               "page": "P1"})
            for p in job["add"]:
                for pin, net in p["pins"].items():
                    mapped.append({"ref": p["ref"], "pin": pin, "net": net,
                                   "componentId": "c-" + p["ref"],
                                   "wireId": "w-new", "labelId": "l-new",
                                   "page": "P2"})
            return {"removed": len(job["remove"]), "added": len(job["add"]),
                    "errors": [], "map": mapped, "basePage": "P1",
                    "addedPage": "P2"}
        if "pcb_PrimitiveComponent.create" in js:
            job = self._job(js)
            self.jobs.append("pcb")
            pads = []
            for p in job["parts"]:
                for pin, net in p["pins"].items():
                    pads.append({"ref": p["ref"], "pin": pin,
                                 "x": p["x"], "y": p["y"],
                                 "shape": ["RECT", 40, 40], "net": net,
                                 "layer": 1})
            return {"added": len(job["parts"]), "pads": pads, "errors": []}
        if "startAutoRouting" in js:
            job = self._job(js)
            self.jobs.append("autoroute")
            return {"state": "completed", "rats": [], "errors": [],
                    "createdKeepouts": len(job.get("keepouts") or [])}
        if "sch_Drc.check" in js:
            parts = {ref: {"supplierId": inst.get("lcsc")}
                     for ref, inst in (self.board.get("instances") or {}).items()
                     if isinstance(inst, dict) and inst.get("lcsc")}
            return {"erc_ok": True, "erc_errors": 0, "erc_rules": [],
                    "erc_count": 0, "erc_warnings": 0, "drc_ok": True,
                    "drc_count": 0, "drc_details": [], "drc_groups": {},
                    "dfm_ok": None, "dfm_error": "private build only",
                    "rats": [], "pads": self._pads(), "parts": parts,
                    "errors": []}
        if "getAllPinsByPrimitiveId" in js:
            return {"pads": list(_USB_PADS), "errors": []}
        return {}


def _runtime_parts(board: dict) -> dict:
    catalog = Catalog.load(CFG.parts_catalog)
    out = {}
    for inst in board["instances"].values():
        part = catalog.by_lcsc(inst["lcsc"])
        out[inst["lcsc"]] = {
            "library_uuid": "lib-" + inst["lcsc"],
            "symbol_name": part.get("symbol", {}).get("name") or part["mpn"],
            "symbol_uuid": "sym-" + inst["lcsc"],
            "footprint_uuid": "fp-" + inst["lcsc"],
            "device_uuid": part.get("device_uuid") or "dev-" + inst["lcsc"],
            "align_x": 0.0, "align_y": 0.0,
        }
    return out


def _design_map(board: dict) -> list[dict]:
    entries = []
    for net, members in board["nets"].items():
        for member in members:
            ref, _, pin = member.partition(".")
            entry = {"ref": ref, "pin": pin, "net": net,
                     "componentId": "c-" + ref,
                     "wireId": f"w-{ref}-{pin}"}
            if net == "+5V":
                entry["flagId"] = f"f-{ref}-{pin}"
            else:
                entry["labelId"] = f"l-{ref}-{pin}"
            entries.append(entry)
    return entries


@pytest.fixture()
def boards(tmp_path):
    res = create("5V USB 555 呼吸灯，板子 30x20mm，成本 10 元",
                 tmp_path / "blink1", CFG, use_eda=False)
    before = res.project.read_doc("board")
    after = copy.deepcopy(before)
    catalog = Catalog.load(CFG.parts_catalog)
    _add_rgb(after, catalog)
    _add_button(after, catalog)
    return before, after


def test_added_parts_are_placed_clear_of_existing(boards):
    before, after = boards
    catalog = Catalog.load(CFG.parts_catalog)
    base = place(before, catalog)
    added = _place_added_pcb(before, after, catalog)
    assert set(added) == {"D2", "R10", "R11", "R12", "SW2", "R13"}

    boxes = {r: _box(p, *package_size_mil(before["instances"][r]["package"]))
             for r, p in base.items()}
    outline = after["board"]["outline"]
    from hwagent.eda.base import mm_to_mil
    width = mm_to_mil(outline["width_mm"])
    height = mm_to_mil(outline["height_mm"])
    for ref, pos in added.items():
        box = _box(pos, *package_size_mil(after["instances"][ref]["package"]))
        assert not any(_overlap(box, other) for other in boxes.values()), ref
        assert box[0] >= -width / 2 and box[2] <= width / 2
        assert box[1] >= -height / 2 and box[3] <= height / 2
        boxes[ref] = box


def test_added_symbols_use_on_sheet_p2_grid(boards):
    before, after = boards
    pos = _place_added_symbols(before, after, _runtime_parts(after))
    assert set(pos) == {"D2", "R10", "R11", "R12", "SW2", "R13"}
    for x, y in pos.values():
        assert SYM_MARGIN <= x <= A4_W - SYM_MARGIN
        assert SYM_MARGIN <= y <= A4_H - SYM_MARGIN


def test_added_symbols_continue_after_existing_p2_index(boards):
    """A second revision must not restart the P2 grid at index 0."""
    before, after = boards
    catalog = Catalog.load(CFG.parts_catalog)
    runtime = _runtime_parts(after)
    first = _place_added_symbols(before, after, runtime)

    rgb_before = copy.deepcopy(before)
    _add_rgb(rgb_before, catalog)
    # 10 P2 stubs from the RGB revision seed the next placement index.
    buttons = _place_added_symbols(rgb_before, after, runtime, start_index=10)

    assert set(buttons) == {"SW2", "R13"}
    assert not (set(buttons.values()) & set(first.values()))
    for x, y in buttons.values():
        assert SYM_MARGIN <= x <= A4_W - SYM_MARGIN
        assert SYM_MARGIN <= y <= A4_H - SYM_MARGIN


def test_p2_start_index_counts_symbols_not_stubs():
    """16 stub entries from 6 refs must seed the next symbol at index 6."""
    old_map = []
    for i in range(16):
        old_map.append({"ref": f"R{i % 6}", "pin": str(i), "page": "P2"})
    # Entries on the base page and unrelated dicts do not consume P2 slots.
    old_map.append({"ref": "U1", "pin": "4", "page": "P1"})
    old_map.append("not-a-dict")
    assert _p2_start_index(old_map) == 6


def test_added_symbols_fail_when_p2_has_no_slot(boards):
    before, after = boards
    # Six parts starting at index 13 overflow the 16-slot A4 grid.
    with pytest.raises(EdaError, match="无空位|超出"):
        _place_added_symbols(before, after, _runtime_parts(after),
                             start_index=13)


def test_second_revision_seeds_p2_after_existing_symbols(boards, tmp_path):
    before, after = boards
    catalog = Catalog.load(CFG.parts_catalog)
    rgb = copy.deepcopy(before)
    _add_rgb(rgb, catalog)
    root = tmp_path / "proj"
    root.mkdir()
    (root / "design_map.json").write_text(
        json.dumps(_design_map(before)), encoding="utf-8")

    first = FakePatchAdapter()
    patch_eda(first, root, FakeEda(), before, rgb, _runtime_parts(rgb),
              catalog=catalog)
    old_map = json.loads((root / "design_map.json").read_text("utf-8"))
    p2 = [e for e in old_map if e.get("page") == "P2"]
    assert p2
    old_pos = {(e["x"], e["y"]) for e in p2 if "x" in e and "y" in e}
    assert old_pos  # positions are recorded for future auditing

    second = FakePatchAdapter()
    patch_eda(second, root, FakeEda(), rgb, after, _runtime_parts(after),
              catalog=catalog)
    sch = {j["kind"]: j for j in second.jobs}["schematic"]
    new_pos = {(p["x"], p["y"]) for p in sch["add"]}
    assert new_pos
    assert not (new_pos & old_pos)

    final_map = json.loads((root / "design_map.json").read_text("utf-8"))
    final_p2 = [e for e in final_map if e.get("page") == "P2"]
    assert len(final_p2) > len(p2)
    assert all("x" in e and "y" in e for e in final_p2)


def _usb_board(extra_part: bool = False) -> dict:
    board = {
        "board": {"outline": {"shape": "rect",
                              "width_mm": 30, "height_mm": 20}},
        "instances": {"J1": {"kind": "connector", "package": "USB-C-SMD"}},
        "nets": {},
    }
    if extra_part:
        board["instances"]["R1"] = {"kind": "resistor", "package": "R0805",
                                    "lcsc": "R1LCSC"}
        board["nets"]["+5V"] = ["R1.1"]
    return board


def _usb_runtime() -> dict:
    return {"R1LCSC": {"library_uuid": "lib-R1", "symbol_name": "R",
                       "device_uuid": "dev-R1"}}


# A USB-C 16P connector reports 16 pads; the keepout builder refuses a
# partial (<12) map because the body rectangle would not cover the shell.
_USB_PADS = [
    {"ref": "J1", "pin": str(i + 1),
     "x": (i % 8) * 40, "y": 0 if i < 8 else 100,
     "shape": ["RECT", 20, 40],
     "net": "GND" if i in (0, 7, 8, 15) else "+5V",
     "layer": 1}
    for i in range(16)
]


class _NoUsbPads(FakePatchAdapter):
    def invoke(self, session, js, timeout_ms=120_000):
        if ("getAllPinsByPrimitiveId" in js
                and "pcb_PrimitiveComponent.create" not in js
                and "startAutoRouting" not in js):
            return {"pads": [], "errors": []}
        return super().invoke(session, js, timeout_ms)


class _UsbPads(FakePatchAdapter):
    def invoke(self, session, js, timeout_ms=120_000):
        if ("getAllPinsByPrimitiveId" in js
                and "pcb_PrimitiveComponent.create" not in js
                and "startAutoRouting" not in js):
            return {"pads": list(_USB_PADS), "errors": []}
        return super().invoke(session, js, timeout_ms)


def test_usb_keepouts_fail_closed_without_pads():
    board = _usb_board()
    with pytest.raises(EdaError, match="USB"):
        _usb_keepouts(board, [])
    with pytest.raises(EdaError, match="USB"):
        _usb_keepouts(board, None)


def test_usb_keepouts_cover_connector_body():
    board = _usb_board()
    keepouts = _usb_keepouts(board, list(_USB_PADS))
    assert keepouts
    assert any(k.get("ref") == "J1" for k in keepouts)


def test_usb_keepouts_fail_closed_on_partial_pad_map():
    board = _usb_board()
    partial = _USB_PADS[:4]
    with pytest.raises(EdaError, match="焊盘不完整"):
        _usb_keepouts(board, partial)


def test_patch_fails_closed_when_usb_pads_missing(tmp_path):
    before = _usb_board()
    after = _usb_board(extra_part=True)
    with pytest.raises(EdaError, match="USB"):
        patch_eda(_NoUsbPads(), tmp_path, FakeEda(), before, after,
                  _usb_runtime())


def test_patch_recreates_usb_keepouts(tmp_path):
    before = _usb_board()
    after = _usb_board(extra_part=True)
    adapter = _UsbPads()
    out = patch_eda(adapter, tmp_path, FakeEda(), before, after, _usb_runtime())
    assert out["keepouts"]
    kinds = {j["kind"]: j for j in adapter.jobs}
    assert kinds["autoroute"]["keepouts"] == out["keepouts"]
    # eda.json must record what the editor created, not just what we requested.
    assert out["keepouts_created"] == len(out["keepouts"])


def test_patch_fails_closed_on_keepout_errors(tmp_path):
    before = _usb_board()
    after = _usb_board(extra_part=True)

    class BadKeepout(_UsbPads):
        def invoke(self, session, js, timeout_ms=120_000):
            if "startAutoRouting" in js:
                return {"state": "completed", "rats": [],
                        "errors": ["keepout: BOOM"]}
            return super().invoke(session, js, timeout_ms)

    with pytest.raises(EdaError, match="禁布区"):
        patch_eda(BadKeepout(), tmp_path, FakeEda(), before, after,
                  _usb_runtime())


def test_patch_is_noop_without_delta(boards, tmp_path):
    _before, after = boards
    adapter = FakePatchAdapter()
    out = patch_eda(adapter, tmp_path, FakeEda(), after, after,
                    _runtime_parts(after))
    assert adapter.invokes == []
    assert out["used_editor_fallback"] is False
    assert out["autoroute"] is None
    assert out["keepouts"] == []


def test_patch_targets_only_changed_pin_and_new_parts(boards, tmp_path):
    before, after = boards
    root = tmp_path / "proj"
    root.mkdir()
    (root / "design_map.json").write_text(
        json.dumps(_design_map(before)), encoding="utf-8")
    adapter = FakePatchAdapter()

    out = patch_eda(adapter, root, FakeEda(), before, after,
                    _runtime_parts(after), catalog=Catalog.load(CFG.parts_catalog))

    assert out["used_editor_fallback"] is True
    assert out["rats"] == []
    kinds = {j["kind"]: j for j in adapter.jobs}
    schematic = kinds["schematic"]
    assert [(e["ref"], e["pin"]) for e in schematic["remove"]] == [("U1", "4")]
    assert [(c["ref"], c["pin"], c["net"]) for c in schematic["changed"]] == [
        ("U1", "4", "RESET")]
    assert {p["ref"] for p in schematic["add"]} == {
        "D2", "R10", "R11", "R12", "SW2", "R13"}
    assert {p["ref"] for p in kinds["pcb"]["parts"]} == {
        "D2", "R10", "R11", "R12", "SW2", "R13"}
    # The changed pin must also move on the PCB, not only in the schematic.
    assert kinds["pcb"]["changes"] == [
        {"ref": "U1", "pin": "4", "net": "RESET"}]
    # The USB-C body keepout is rebuilt from the full pad map.
    assert kinds["autoroute"]["keepouts"]
    assert out["keepouts"] == kinds["autoroute"]["keepouts"]

    new_map = json.loads((root / "design_map.json").read_text("utf-8"))
    updated = {(e["ref"], e["pin"]): e["net"] for e in new_map}
    assert updated[("U1", "4")] == "RESET"
    assert updated[("SW2", "1")] == "RESET"
    assert updated[("D2", "2")] == "+5V"
    # Every new map entry records the page it was added to.
    pages = {(e["ref"], e["pin"]): e["page"] for e in new_map if e.get("page")}
    assert pages[("U1", "4")] == "P1"
    assert pages[("SW2", "1")] == "P2"
    assert pages[("D2", "2")] == "P2"


def test_patch_fails_closed_without_design_map(boards, tmp_path):
    before, after = boards
    with pytest.raises(EdaError, match="design_map"):
        patch_eda(FakePatchAdapter(), tmp_path, FakeEda(), before, after,
                  _runtime_parts(after), catalog=Catalog.load(CFG.parts_catalog))


def test_patch_propagates_schematic_errors(boards, tmp_path):
    before, after = boards
    (tmp_path / "design_map.json").write_text(
        json.dumps(_design_map(before)), encoding="utf-8")

    class Broken(FakePatchAdapter):
        def invoke(self, session, js, timeout_ms=120_000):
            if "sch_SourcePrimitiveComponent.add" in js:
                return {"removed": 0, "added": 0, "errors": ["wire U1.4: BOOM"],
                        "map": []}
            return super().invoke(session, js, timeout_ms)

    with pytest.raises(EdaError, match="BOOM"):
        patch_eda(Broken(), tmp_path, FakeEda(), before, after,
                  _runtime_parts(after), catalog=Catalog.load(CFG.parts_catalog))


def test_patch_propagates_unfinished_autoroute(boards, tmp_path):
    before, after = boards
    (tmp_path / "design_map.json").write_text(
        json.dumps(_design_map(before)), encoding="utf-8")

    class Timeout(FakePatchAdapter):
        def invoke(self, session, js, timeout_ms=120_000):
            if "startAutoRouting" in js:
                return {"state": "timeout", "rats": ["GND"], "errors": []}
            return super().invoke(session, js, timeout_ms)

    with pytest.raises(EdaError, match="未完成"):
        patch_eda(Timeout(), tmp_path, FakeEda(), before, after,
                  _runtime_parts(after), catalog=Catalog.load(CFG.parts_catalog))


def test_revise_no_eprj3_stays_offline(tmp_path):
    res = create("555 呼吸灯", tmp_path / "p1", CFG, use_eda=False)
    out = revise(res.project, "LED换成RGB三色，并增加停止/启动按键", CFG)
    assert out.verify.passed is True
    eda = json.loads((tmp_path / "p1" / "eda.json").read_text("utf-8"))
    assert eda["used_eda"] is False
    assert eda["degraded"] == "no_eprj3"


def test_revise_same_prompt_is_idempotent(tmp_path):
    """Re-running the same revision must not duplicate parts or re-patch EDA."""
    res = create("555 呼吸灯", tmp_path / "p1", CFG, use_eda=False)
    folder = tmp_path / "p1" / "project.eprj3"
    folder.mkdir()
    (folder / "p1.eprj3").write_text("{}", encoding="utf-8")
    # The live path needs the original project's primitive map to remove the
    # changed U1.4 stub.
    (tmp_path / "p1" / "design_map.json").write_text(
        json.dumps(_design_map(res.project.read_doc("board"))), encoding="utf-8")

    # The adapter's editor verdict must describe the fully revised board, which
    # is also the board after the second (no-op) revision.
    final = copy.deepcopy(res.project.read_doc("board"))
    catalog = Catalog.load(CFG.parts_catalog)
    _add_rgb(final, catalog)
    _add_button(final, catalog)
    adapter = FakeReviseAdapter(final)

    prompt = "LED换成RGB三色，并增加停止/启动按键"
    first = revise(res.project, prompt, CFG, adapter=adapter,
                   export_artifacts=False)
    assert first.verify.passed is True, first.verify.to_dict()
    board_once = res.project.read_doc("board")
    map_once = (tmp_path / "p1" / "design_map.json").read_text("utf-8")
    jobs_once = list(adapter.jobs)
    assert jobs_once == ["schematic", "pcb", "autoroute"]

    second = revise(res.project, prompt, CFG, adapter=adapter,
                    export_artifacts=False)
    assert second.changes == []
    assert second.verify.passed is True, second.verify.to_dict()
    board_twice = res.project.read_doc("board")
    assert board_twice["instances"] == board_once["instances"]
    assert board_twice["nets"] == board_once["nets"]
    # The second EDA patch is a no-op: no schematic/PCB/autoroute job ran and
    # the design map is byte-identical.
    assert adapter.jobs == jobs_once
    assert (tmp_path / "p1" / "design_map.json").read_text("utf-8") == map_once
    eda = json.loads((tmp_path / "p1" / "eda.json").read_text("utf-8"))
    assert eda["used_eda"] is True
    assert eda["used_editor_fallback"] is False
    assert eda["keepouts"] == 0
    assert eda["rats"] == []


def test_revise_live_path_constructs_project_before_resolving(tmp_path):
    """Guards the EdaProject construction on the real patch path."""
    res = create("555 呼吸灯", tmp_path / "p1", CFG, use_eda=False)
    folder = tmp_path / "p1" / "project.eprj3"
    folder.mkdir()
    (folder / "p1.eprj3").write_text("{}", encoding="utf-8")

    class ResolveFails:
        available = True

        def open(self, path):
            return "s1"

        def close(self, session):
            pass

        def invoke(self, session, js, timeout_ms=120_000):
            raise EdaError("模拟在线库失败")

    out = revise(res.project, "LED换成RGB三色，并增加停止/启动按键", CFG,
                 adapter=ResolveFails())
    assert out.verify.passed is False
    eda = json.loads((tmp_path / "p1" / "eda.json").read_text("utf-8"))
    assert "模拟在线库失败" in eda["failure"]
    # A wrong EdaProject arity would surface as a TypeError here.
    assert "doc_counts" not in eda["failure"]


def test_revise_eda_failure_is_visible(tmp_path):
    res = create("555 呼吸灯", tmp_path / "p1", CFG, use_eda=False)
    folder = tmp_path / "p1" / "project.eprj3"
    folder.mkdir()
    (folder / "p1.eprj3").write_text("{}", encoding="utf-8")

    class OpenFails:
        available = True

        def open(self, path):
            raise EdaError("模拟：打开工程失败")

        def close(self, session):
            pass

    out = revise(res.project, "LED换成RGB三色，并增加停止/启动按键", CFG,
                 adapter=OpenFails())
    assert out.verify.passed is False
    checks = {c.name: c.status for c in out.verify.checks}
    assert checks.get("eda_revision") == "fail"
    assert "EDA 增量改版失败" in out.verify.unverified
    # The offline revision itself still landed for inspection.
    board = res.project.read_doc("board")
    assert {"D2", "SW2", "R13"} <= set(board["instances"])
    verify = json.loads((tmp_path / "p1" / "verify.json").read_text("utf-8"))
    assert verify["passed"] is False
    eda = json.loads((tmp_path / "p1" / "eda.json").read_text("utf-8"))
    assert "打开工程失败" in eda["failure"]
