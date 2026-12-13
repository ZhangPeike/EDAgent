"""Full editor acceptance for cases ①②③.

These drive the real 嘉立创EDA CLI (``lceda-pro``) and are skipped when it is
absent or ``HWAGENT_EDA=0``.  Verdicts come only from the editor: the known
headless ``Netlist Error`` is allowed as an *unverified* limitation, never as a
pass, and every export must exist on disk.
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest

from hwagent.config import Config
from hwagent.pipeline import create
from hwagent.revise import revise

ROOT = Path(__file__).resolve().parents[1]
# Explicitly disable the LLM (equivalent to ``new --no-llm``) so planning is
# the deterministic rules fallback even when the ambient environment exports
# HWAGENT_LLM_BASE_URL / HWAGENT_LLM_API_KEY.
CFG = Config(base_url=None, api_key=None,
             parts_catalog=str(ROOT / "hardware-knowledge/parts/catalog.json"),
             rules_dir=str(ROOT / "hardware-knowledge/interfaces"))

pytestmark = pytest.mark.skipif(
    shutil.which("lceda-pro") is None or os.environ.get("HWAGENT_EDA") == "0",
    reason="嘉立创EDA CLI 未安装或 HWAGENT_EDA=0")

EXPORTS = ("gerber.zip", "bom.xlsx", "pick-and-place.xlsx",
           "board.step", "pcb-2d.png")

# Read the real PCB state (outline polyline on layer 11, layer stack, pad
# nets) so E2E can prove the revision did not move the locked outline/layers
# and did move U1.4 to RESET.
PCB_PROBE_JS = r"""
for (let i = 0; i < 30; i++) {
  const cur = await eda.dmt_Project.getCurrentProjectInfo().catch(() => null);
  if (cur) break;
  await new Promise(r => eda.sys_Timer.setTimeoutTimer('pp' + i, 500, r));
}
const cur = await eda.dmt_Project.getCurrentProjectInfo();
if (!cur) throw new Error('工程未就绪');
await eda.dmt_Project.waitForReady(cur.uuid).catch(() => false);
const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
if (!pcbs || !pcbs.length) throw new Error('工程内没有 PCB 文档');
const pcb = pcbs[0];
const tab = await eda.dmt_EditorControl.openDocument(pcb.uuid);
if (tab) { await eda.dmt_EditorControl.waitForDocumentReady(tab, 60000);
           await eda.dmt_EditorControl.activateDocument(tab); }
const res = { copper: null, layerIds: [], outline: [], pads: [] };
try { res.copper = await eda.pcb_Layer.getTheNumberOfCopperLayers(); }
catch (e) {}
try {
  res.layerIds = (await eda.pcb_Layer.getAllLayers())
    .map(l => Number(l.id)).sort((a, b) => a - b);
} catch (e) {}
const ids = await eda.pcb_PrimitivePolyline.getAllPrimitiveId();
for (const id of (ids || [])) {
  const p = await eda.pcb_PrimitivePolyline.get(id);
  if (!p || Number(p.getState_Layer()) !== 11) continue;
  let poly = null;
  try { poly = p.getState_Polygon(); } catch (e) {}
  res.outline.push({ layer: Number(p.getState_Layer()),
                     width: Number(p.getState_LineWidth()), poly });
}
const cids = await eda.pcb_PrimitiveComponent.getAllPrimitiveId();
for (const id of (cids || [])) {
  const c = await eda.pcb_PrimitiveComponent.get(id);
  const ref = c && c.getState_Designator ? c.getState_Designator() : '';
  const pins = await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(id);
  for (const p of (pins || [])) {
    const pad = await eda.pcb_PrimitivePad.get(p.getState_PrimitiveId());
    if (!pad) continue;
    res.pads.push({ ref, pin: String(p.getState_PadNumber()),
                    net: String(pad.getState_Net() || '') });
  }
}
return res;
"""


def _status(verify):
    return {c["name"]: c["status"] for c in verify.to_dict()["checks"]}


def _eprj3(root: Path) -> Path:
    folder = root / "project.eprj3"
    assert folder.is_dir(), f"缺少 {folder}"
    files = list(folder.glob("*.eprj3"))
    assert files, f"{folder} 中没有 .eprj3"
    return files[0]


def _assert_exports(root: Path) -> None:
    for name in EXPORTS:
        hits = list(root.rglob(name))
        assert hits, f"缺少导出文件 {name}"
        assert any(p.is_file() and p.stat().st_size > 0 for p in hits), name


def _pcb_probe(root: Path) -> dict:
    """Query the saved PCB: copper/layer stack, outline polylines, pad nets."""
    from hwagent.eda.lceda import LcedaAdapter

    adapter = LcedaAdapter()
    session = adapter.open(_eprj3(root))
    try:
        out = adapter.invoke(session, PCB_PROBE_JS, timeout_ms=180_000)
    finally:
        adapter.close(session)
    assert isinstance(out, dict), out
    return out


def _outline(out: dict) -> list:
    return sorted(out.get("outline") or [],
                  key=lambda x: json.dumps(x, sort_keys=True))


def _assert_probe_populated(probe: dict) -> None:
    """A null/empty probe would make the before/after invariants vacuous."""
    assert probe.get("copper") is not None, probe
    assert probe.get("layerIds"), probe
    assert probe.get("outline"), probe
    assert probe.get("pads"), probe


def _erc_detail(verify) -> dict:
    for check in verify.to_dict()["checks"]:
        if check["name"] != "eda_erc":
            continue
        raw = (check.get("details") or [{}])[0]
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except json.JSONDecodeError:
                return {}
        return raw if isinstance(raw, dict) else {}
    return {}


def _assert_common_verdicts(verify) -> None:
    st = _status(verify)
    assert st["eda_erc"] == "pass", st
    assert st["eda_drc"] == "pass", st
    assert st["eda_netlist_compare"] == "pass", st
    assert st["eda_ratlines"] == "pass", st
    # The known headless importChanges limitation must stay unverified.
    if "eda_netlist_error" in st:
        assert st["eda_netlist_error"] == "unverified"
    # Export genuinely ran, so its stale label is gone; DFM/known netlist
    # error may still keep `complete` honestly false.
    assert "Gerber/BOM 导出 (嘉立创EDA)" not in verify.unverified


def test_case1_555_full_eda(tmp_path):
    res = create("5V USB 555 呼吸灯，板子 30x20mm，成本 10 元",
                 tmp_path / "blink1", CFG, use_eda=True)
    assert res.verify.passed is True, res.verify.to_dict()
    _eprj3(tmp_path / "blink1")
    _assert_common_verdicts(res.verify)
    _assert_exports(tmp_path / "blink1")
    eda = json.loads((tmp_path / "blink1" / "eda.json").read_text("utf-8"))
    assert eda["used_eda"] is True
    assert eda["failure"] is None and eda["export_error"] is None
    assert set(EXPORTS) <= set(eda["export_files"])
    # DFM is private-build-only headless, so the run is not "complete".
    assert res.verify.complete is False
    assert any("DFM" in u for u in res.verify.unverified)


def test_case3_ch340n_full_eda(tmp_path):
    res = create("USB Type-C转串口模块，用CH340N，带电源指示灯和TX/RX指示灯",
                 tmp_path / "u2s1", CFG, use_eda=True)
    assert res.verify.passed is True, res.verify.to_dict()
    _eprj3(tmp_path / "u2s1")
    _assert_common_verdicts(res.verify)
    _assert_exports(tmp_path / "u2s1")
    eda = json.loads((tmp_path / "u2s1" / "eda.json").read_text("utf-8"))
    assert eda["used_eda"] is True
    assert eda["failure"] is None and eda["export_error"] is None
    # The USB-C body is where the editor router would run copper under the
    # connector; the recorded fallback must have been used and left no rats.
    assert eda["used_editor_fallback"] is True
    assert eda["unrouted"] == []


def test_case2_revise_eda(tmp_path):
    res = create("555 呼吸灯", tmp_path / "blink1", CFG, use_eda=True)
    assert res.verify.passed is True, res.verify.to_dict()
    before = res.project.read_doc("board")
    before_outline = before["board"]["outline"]
    before_pcb = _pcb_probe(tmp_path / "blink1")

    out = revise(res.project, "LED换成RGB三色，并增加停止/启动按键", CFG)
    assert out.verify.passed is True, out.verify.to_dict()
    _assert_common_verdicts(out.verify)
    _eprj3(tmp_path / "blink1")
    _assert_exports(tmp_path / "blink1")
    after_pcb = _pcb_probe(tmp_path / "blink1")

    board = res.project.read_doc("board")
    assert {"D2", "R10", "R11", "R12", "SW2", "R13"} <= set(board["instances"])
    assert board["nets"]["RESET"] == ["U1.4", "R13.2", "SW2.1", "SW2.2"]
    # Locked constraints: the board outline must not move.
    assert board["board"]["outline"] == before_outline
    # ... and neither must the PCB outline/layer stack. Guard that both probes
    # actually returned data so the comparison cannot pass vacuously.
    _assert_probe_populated(before_pcb)
    _assert_probe_populated(after_pcb)
    assert after_pcb["copper"] == before_pcb["copper"]
    assert after_pcb["layerIds"] == before_pcb["layerIds"]
    assert _outline(after_pcb) == _outline(before_pcb)
    # The changed pin must land on RESET on the real PCB too.
    pads = {(p["ref"], p["pin"]): p["net"] for p in after_pcb["pads"]}
    assert pads[("U1", "4")] == "RESET"

    # ERC: warnings are recorded (verify.json details), but the added symbols
    # must no longer sit outside the A4 sheet.
    erc = _erc_detail(out.verify)
    assert "OBJECTOUTSIDESHEET" not in (erc.get("rules") or []), erc
    # Only errors fail the gate; a remaining warning such as ATTRMATCHCODE is
    # reported in verify.json/report instead of being hidden.
    assert erc.get("errors") in (0, None)

    eda = json.loads((tmp_path / "blink1" / "eda.json").read_text("utf-8"))
    assert eda["used_eda"] is True
    assert eda["failure"] is None and eda["export_error"] is None
    assert eda["used_editor_fallback"] is True
    assert eda["keepouts"] >= 1  # USB-C body keepout rebuilt
    assert eda["rats"] == []
    assert any(r.get("kind") == "eda_revision"
               and r.get("used_editor_fallback") is True
               and r.get("keepouts", 0) >= 1
               for r in out.verify.repairs)
