"""Task 11: real `fw` CLI contracts and exit codes."""
from __future__ import annotations

import json

import pytest

from hwagent.cli import main
from hwagent.project import Project

MCU_SIGNALS = {
    "1": {"signal": "VDD", "net": "+3V3", "mode": "POWER"},
    "2": {"signal": "LED1", "net": "LED_K", "mode": "OUTPUT_PP"},
    "5": {"signal": "OSC_IN", "net": "HSE_IN", "mode": "INPUT_ANALOG", "alternate": "HSE"},
    "6": {"signal": "OSC_OUT", "net": "HSE_OUT", "mode": "AF_PP", "alternate": "HSE"},
    "7": {"signal": "NRST", "net": "NRST", "mode": "RESET"},
    "8": {"signal": "VSS", "net": "GND", "mode": "POWER"},
    "9": {"signal": "VDD", "net": "+3V3", "mode": "POWER"},
    "10": {"signal": "BTN1", "net": "BTN1", "mode": "INPUT_PULLUP"},
    "23": {"signal": "VSS", "net": "GND", "mode": "POWER"},
    "24": {"signal": "VDD", "net": "+3V3", "mode": "POWER"},
    "30": {"signal": "USART1_TX", "net": "UART1_TX", "mode": "AF_PP", "alternate": "USART1"},
    "31": {"signal": "USART1_RX", "net": "UART1_RX", "mode": "INPUT_FLOATING", "alternate": "USART1"},
    "34": {"signal": "SWDIO", "net": "SWDIO", "mode": "AF_PP", "alternate": "SYS"},
    "35": {"signal": "VSS", "net": "GND", "mode": "POWER"},
    "36": {"signal": "VDD", "net": "+3V3", "mode": "POWER"},
    "37": {"signal": "SWCLK", "net": "SWCLK", "mode": "AF_PP", "alternate": "SYS"},
    "44": {"signal": "BOOT0", "net": "BOOT0", "mode": "INPUT_PULLDOWN"},
    "47": {"signal": "VSS", "net": "GND", "mode": "POWER"},
    "48": {"signal": "VDD", "net": "+3V3", "mode": "POWER"},
}


def _make_project(tmp_path):
    p = Project.create(tmp_path / "mcu1", "mcu1", "STM32 最小系统")
    nets = {}
    for pin, sig in MCU_SIGNALS.items():
        nets.setdefault(sig["net"], []).append(f"U1.{pin}")
    board = {"schema_version": 1, "kind": "board-model",
             "board": {"name": "mcu1"},
             "instances": {"U1": {"kind": "mcu", "mpn": "STM32F103C8T6",
                                  "signals": MCU_SIGNALS}},
             "nets": nets, "nc_pins": [f"U1.{i}" for i in (3, 4, 11, 12)]}
    pin_map = {pin: sig["net"] for pin, sig in MCU_SIGNALS.items()}
    used = set(MCU_SIGNALS)
    board["nc_pins"] = [f"U1.{i}" for i in range(1, 49) if str(i) not in used]
    p.write_doc("board", board)
    p.write_json("netlist", {"pin_map": {"U1": pin_map},
                             "nc_pins": board["nc_pins"], "nets": nets})
    return p


def test_fw_init_generates_silicon_and_firmware(tmp_path, capsys):
    p = _make_project(tmp_path)
    rc = main(["fw", "init", str(p.root), "--mcu", "STM32F103C8T6", "--json"])
    out = capsys.readouterr().out
    payload = json.loads(out)
    assert rc == 0, payload
    assert payload["status"] == "initialized"
    assert payload["clock"]["sysclk_hz"] == 72_000_000
    assert (p.root / "silicon.yaml").exists()
    assert (p.root / "firmware/app/main.c").exists()
    assert (p.root / "tests/fw/suite.yaml").exists()


def test_report_does_not_fabricate_pass_without_verify(tmp_path):
    p = _make_project(tmp_path)
    assert main(["fw", "init", str(p.root), "--mcu", "STM32F103C8T6", "--json"]) == 0
    html = (p.root / "report.html").read_text(encoding="utf-8")
    assert "未通过" in html
    assert "硬件验证未执行" in html


def test_report_renders_ess_sections(tmp_path):
    p = _make_project(tmp_path)
    assert main(["fw", "init", str(p.root), "--mcu", "STM32F103C8T6", "--json"]) == 0
    html = (p.root / "report.html").read_text(encoding="utf-8")
    assert "固件（ESS）时钟树" in html
    assert "PA9" in html and "UART1_TX" in html
    assert "DMA1_Channel4" in html


def test_fw_init_requires_mcu(tmp_path):
    p = _make_project(tmp_path)
    with pytest.raises(SystemExit) as e:
        main(["fw", "init", str(p.root), "--json"])
    assert e.value.code == 2


def test_fw_init_rejects_pin_conflict(tmp_path, capsys):
    p = _make_project(tmp_path)
    board = p.read_doc("board")
    board["instances"]["U1"]["signals"]["30"]["net"] = "WRONG"
    p.write_doc("board", board)
    rc = main(["fw", "init", str(p.root), "--mcu", "STM32F103C8T6", "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert rc == 1
    assert payload["status"] == "fail"
    assert payload["errors"]


def test_fw_build_missing_toolchain_exit_1(tmp_path, monkeypatch, capsys):
    p = _make_project(tmp_path)
    assert main(["fw", "init", str(p.root), "--mcu", "STM32F103C8T6", "--json"]) == 0
    capsys.readouterr()
    import hwagent.ess.build as b

    class T:
        found = False
        path = None
        version = None
        name = "arm-none-eabi-gcc"

        def to_dict(self):
            return {"name": self.name, "found": False}
    monkeypatch.setattr(b, "detect_toolchain", lambda *a, **k: {"arm-none-eabi-gcc": T()})
    rc = main(["fw", "build", str(p.root), "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert rc == 1
    assert payload["status"] == "unverified"
    assert any("未构建" in u for u in payload["unverified"])


def test_fw_check_without_build_exit_1(tmp_path, capsys):
    p = _make_project(tmp_path)
    assert main(["fw", "init", str(p.root), "--mcu", "STM32F103C8T6", "--json"]) == 0
    capsys.readouterr()
    rc = main(["fw", "check", str(p.root), "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert rc == 1
    assert payload["status"] == "unverified"


def test_fw_test_sim_unavailable_exit_1(tmp_path, monkeypatch, capsys):
    p = _make_project(tmp_path)
    assert main(["fw", "init", str(p.root), "--mcu", "STM32F103C8T6", "--json"]) == 0
    capsys.readouterr()
    monkeypatch.setattr("shutil.which", lambda _: None)
    rc = main(["fw", "test", str(p.root), "--target", "sim", "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert rc == 1
    assert payload["status"] == "unverified"


def test_app_is_still_stub(capsys):
    assert main(["app", "new", "ugv-av", "-o", "x"]) == 3


def test_fw_help_lists_subcommands():
    from hwagent.cli import build_parser
    parser = build_parser()
    args = parser.parse_args(["fw", "init", "p", "--mcu", "X"])
    assert args.cmd == "fw" and args.fw_cmd == "init"
