from pathlib import Path

from hwagent.config import Config
from hwagent.pipeline import create
from hwagent.revise import parse_delta, revise

ROOT = Path(__file__).resolve().parents[1]
CFG = Config(parts_catalog=str(ROOT / "hardware-knowledge/parts/catalog.json"),
             rules_dir=str(ROOT / "hardware-knowledge/interfaces"))


def test_parse_delta():
    assert parse_delta("LED换成RGB三色，并增加停止/启动按键") == {"rgb", "button"}
    assert parse_delta("加一个按键") == {"button"}


def test_revise_adds_parts_and_keeps_locked_outline(tmp_path):
    res = create("5V USB 555 呼吸灯，板子 30x20mm，成本 10 元",
                 tmp_path / "p1", CFG, use_eda=False)
    board_before = res.project.read_doc("board")
    out = revise(res.project, "LED换成RGB三色，并增加停止/启动按键", CFG)
    assert out.verify.passed is True
    board_after = res.project.read_doc("board")
    assert board_after["board"]["outline"] == board_before["board"]["outline"]
    assert {"D2", "R10", "R11", "R12", "SW2", "R13"} <= set(board_after["instances"])
    assert board_after["nets"]["CAP"] == board_before["nets"]["CAP"]
    assert "RESET" in board_after["nets"]
    assert any(c["kind"] == "add_rgb" for c in out.changes)
    assert any(c["kind"] == "add_button" for c in out.changes)


def test_revise_rejects_unsupported_delta(tmp_path):
    res = create("555 呼吸灯", tmp_path / "p1", CFG, use_eda=False)
    import pytest
    from hwagent.errors import UnsupportedRequest
    with pytest.raises(UnsupportedRequest):
        revise(res.project, "把板框改成 40x30", CFG)


def test_revise_rejects_non_555_project(tmp_path):
    import pytest
    from hwagent.errors import UnsupportedRequest
    res = create("USB Type-C转串口模块，用CH340N，带电源指示灯和TX/RX指示灯",
                 tmp_path / "u2s1", CFG, use_eda=False)
    with pytest.raises(UnsupportedRequest):
        revise(res.project, "LED换成RGB三色", CFG)
    with pytest.raises(UnsupportedRequest):
        revise(res.project, "加一个停止按键", CFG)
