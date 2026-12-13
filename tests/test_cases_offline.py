# tests/test_cases_offline.py
import json
from pathlib import Path

from hwagent import cli

ROOT = Path(__file__).resolve().parents[1]


def _run(args, capsys, monkeypatch, tmp_path):
    monkeypatch.setenv("HWAGENT_CONFIG", str(tmp_path / "none.yaml"))
    # Guarantee the offline path even if the CI host exports LLM credentials.
    monkeypatch.delenv("HWAGENT_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("HWAGENT_LLM_API_KEY", raising=False)
    rc = cli.main(args)
    out = capsys.readouterr().out
    return rc, (json.loads(out) if out.strip().startswith("{") else out)


def test_case1_555(tmp_path, capsys, monkeypatch):
    rc, out = _run(["new",
                    "设计一个5V USB供电的555 LED呼吸灯，成本不超过10元，板子不大于30x20mm",
                    "-o", str(tmp_path / "blink1"), "--json", "--no-llm", "--offline"],
                   capsys, monkeypatch, tmp_path)
    assert rc == 0
    assert out["project"]["instances"] == 14
    assert out["verify"]["metrics"]["cost_cny"] <= 10
    assert out["verify"]["metrics"]["area_mm2"] == 600
    assert out["verify"]["complete"] is False
    assert (tmp_path / "blink1" / "report.html").exists()


def test_case2_revise(tmp_path, capsys, monkeypatch):
    _run(["new", "555 呼吸灯", "-o", str(tmp_path / "blink1"), "--no-llm", "--offline"],
         capsys, monkeypatch, tmp_path)
    rc, out = _run(["revise", str(tmp_path / "blink1"),
                    "LED换成RGB三色，并增加停止/启动按键", "--json"],
                   capsys, monkeypatch, tmp_path)
    assert rc == 0
    assert out["verify"]["passed"] is True
    assert {c["kind"] for c in out["changes"]} == {"add_rgb", "add_button"}


def test_case3_ch340n(tmp_path, capsys, monkeypatch):
    rc, out = _run(["new",
                    "USB Type-C转串口模块，用CH340N，带电源指示灯和TX/RX指示灯",
                    "-o", str(tmp_path / "u2s1"), "--json", "--no-llm", "--offline"],
                   capsys, monkeypatch, tmp_path)
    assert rc == 0
    assert out["project"]["instances"] == 13
    assert out["verify"]["passed"] is True
    assert any("ERC" in u for u in out["verify"]["unverified"])
