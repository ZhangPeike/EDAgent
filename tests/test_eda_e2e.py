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
CFG = Config(parts_catalog=str(ROOT / "hardware-knowledge/parts/catalog.json"),
             rules_dir=str(ROOT / "hardware-knowledge/interfaces"))

pytestmark = pytest.mark.skipif(
    shutil.which("lceda-pro") is None or os.environ.get("HWAGENT_EDA") == "0",
    reason="嘉立创EDA CLI 未安装或 HWAGENT_EDA=0")

EXPORTS = ("gerber.zip", "bom.xlsx", "pick-and-place.xlsx",
           "board.step", "pcb-2d.png")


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

    out = revise(res.project, "LED换成RGB三色，并增加停止/启动按键", CFG)
    assert out.verify.passed is True, out.verify.to_dict()
    _assert_common_verdicts(out.verify)
    _eprj3(tmp_path / "blink1")
    _assert_exports(tmp_path / "blink1")

    board = res.project.read_doc("board")
    assert {"D2", "R10", "R11", "R12", "SW2", "R13"} <= set(board["instances"])
    assert board["nets"]["RESET"] == ["U1.4", "R13.2", "SW2.1", "SW2.2"]
    # Locked constraints: the board outline must not move.
    assert board["board"]["outline"] == before_outline

    eda = json.loads((tmp_path / "blink1" / "eda.json").read_text("utf-8"))
    assert eda["used_eda"] is True
    assert eda["failure"] is None and eda["export_error"] is None
    assert eda["used_editor_fallback"] is True
    assert eda["rats"] == []
    assert any(r.get("kind") == "eda_revision"
               and r.get("used_editor_fallback") is True
               for r in out.verify.repairs)
