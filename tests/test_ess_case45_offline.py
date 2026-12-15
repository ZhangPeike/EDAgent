"""Task 13: case ④/⑤ end-to-end (offline ESS chain + gated case-④ new)."""
from __future__ import annotations

import json
import shutil

import pytest

from hwagent.cli import main
from hwagent.parts.catalog import Catalog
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

TOOLCHAIN = shutil.which("arm-none-eabi-gcc") and shutil.which("cmake") \
    and shutil.which("ninja") and shutil.which("clang-tidy") \
    and shutil.which("cppcheck")


def _make_project(tmp_path):
    p = Project.create(tmp_path / "mcu1", "mcu1", "STM32 最小系统")
    nets = {}
    for pin, sig in MCU_SIGNALS.items():
        nets.setdefault(sig["net"], []).append(f"U1.{pin}")
    used = set(MCU_SIGNALS)
    board = {"schema_version": 1, "kind": "board-model", "board": {"name": "mcu1"},
             "instances": {"U1": {"kind": "mcu", "mpn": "STM32F103C8T6",
                                  "signals": MCU_SIGNALS}},
             "nets": nets,
             "nc_pins": [f"U1.{i}" for i in range(1, 49) if str(i) not in used]}
    pin_map = {pin: sig["net"] for pin, sig in MCU_SIGNALS.items()}
    p.write_doc("board", board)
    p.write_json("netlist", {"pin_map": {"U1": pin_map},
                             "nc_pins": board["nc_pins"], "nets": nets})
    return p


@pytest.mark.skipif(not TOOLCHAIN, reason="ARM 工具链/静态检查器缺失")
def test_case45_ess_chain_end_to_end(tmp_path, capsys):
    p = _make_project(tmp_path)
    assert main(["fw", "init", str(p.root), "--mcu", "STM32F103C8T6", "--json"]) == 0
    capsys.readouterr()

    assert main(["fw", "build", str(p.root), "--json"]) == 0
    capsys.readouterr()
    build = json.loads((p.root / "firmware/build.json").read_text())
    assert build["status"] == "pass"
    assert build["artifacts"]["size"]["flash_pct"] < 100

    assert main(["fw", "check", str(p.root), "--json"]) == 0
    capsys.readouterr()
    static = json.loads((p.root / "firmware/check.json").read_text())
    assert static["errors"] == 0

    assert main(["fw", "test", str(p.root), "--target", "host", "--json"]) == 0
    capsys.readouterr()
    host = json.loads((p.root / "firmware/test.json").read_text())
    assert host["status"] == "pass"
    assert host["summary"]["passed"] >= 3

    rc = main(["fw", "migrate", str(p.root), "--to", "STM32G431CB", "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert rc == 0, payload
    assert payload["passed"] is True
    assert payload["complete"] is False
    cats = {d["category"] for d in payload["diff"]}
    assert {"clock", "pin", "dma"} <= cats
    assert any("DMA/DMAMUX" in u["item"] for u in payload["unsupported"])
    mig = json.loads((p.root / "migration.json").read_text())
    assert mig["to_mcu"] == "STM32G431CB"


@pytest.mark.skipif(not TOOLCHAIN, reason="ARM 工具链缺失")
def test_case5_sim_is_unverified(tmp_path, capsys):
    p = _make_project(tmp_path)
    assert main(["fw", "init", str(p.root), "--mcu", "STM32F103C8T6", "--json"]) == 0
    capsys.readouterr()
    assert main(["fw", "migrate", str(p.root), "--to", "STM32G431CB", "--json"]) == 0
    capsys.readouterr()
    ess = json.loads((p.root / "ess.json").read_text())
    assert ess["test"]["status"] == "unverified"
    assert any("qemu" in u.lower() or "机器" in u for u in ess["test"]["unverified"])


def test_case4_new_offline_gated_on_catalog(tmp_path, capsys, monkeypatch):
    """Case ④ via `new` requires the live-resolved MCU catalog rows."""
    cat = Catalog.load("hardware-knowledge/parts/catalog.json")
    if "stm32f103c8t6_lqfp48" not in cat.entries:
        pytest.skip("STM32 MCU 料号尚未 live 解析入库（需关闭嘉立创EDA GUI 后运行 parts --live）")
    monkeypatch.setenv("HWAGENT_CONFIG", str(tmp_path / "no-config.yaml"))
    rc = main(["new", "STM32F103C8T6 最小系统板：LED、按键、UART 日志",
               "-o", str(tmp_path / "mcu1"), "--no-llm", "--offline", "--json"])
    out = capsys.readouterr().out
    assert rc == 0, out
    payload = json.loads(out)
    assert payload["project"]["instances"] >= 14
