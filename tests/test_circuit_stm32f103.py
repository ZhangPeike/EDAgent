"""Task 4: STM32F103 minimum-system circuit + case-④ planner."""
from __future__ import annotations

import pytest

from hwagent.circuits import build
from hwagent.circuits.stm32f103_min import MCU_SIGNALS, NC_PINS
from hwagent.ess import silicon as S
from hwagent.errors import UnsupportedRequest
from hwagent.planner.rules_fallback import plan


def _spec():
    return plan("STM32F103C8T6 最小系统板：LED、按键、UART 日志")


def test_planner_routes_case4():
    doc = _spec()
    assert doc["design"]["circuit"] == "stm32f103_min_v1"
    assert doc["spec"]["input"]["vin_nominal_v"] == 3.3
    assert any("3.3V" in str(a) or "SWD" in str(a) for a in doc["assumptions"])


def test_planner_rejects_other_supply():
    with pytest.raises(UnsupportedRequest):
        plan("STM32F103C8T6 最小系统板 5V 供电")


def test_template_has_15_parts_and_all_mcu_pins_accounted():
    design = build("stm32f103_min_v1", _spec())
    assert len(design.parts) == 15
    used = set(MCU_SIGNALS)
    nc = {p.split(".")[1] for p in NC_PINS if p.startswith("U1.")}
    assert used | nc == {str(i) for i in range(1, 49)}
    assert used & nc == set()


def test_nets_cover_case4_functions():
    design = build("stm32f103_min_v1", _spec())
    nets = design.nets
    assert {"U1.30", "J2.2"} <= set(nets["UART1_TX"])
    assert {"U1.31", "J2.3"} <= set(nets["UART1_RX"])
    assert {"U1.7", "R1.2"} <= set(nets["NRST"])
    assert {"U1.44", "R2.1"} <= set(nets["BOOT0"])
    assert {"U1.5", "Y1.1", "C1.1"} <= set(nets["HSE_IN"])
    assert {"U1.6", "Y1.2", "C2.1"} <= set(nets["HSE_OUT"])
    assert {"U1.2", "D1.2"} <= set(nets["LED_K"])
    assert {"U1.10", "SW1.1", "SW1.2"} <= set(nets["BTN1"])


def _board_doc():
    design = build("stm32f103_min_v1", _spec())
    return {
        "instances": {k: dict(v) for k, v in design.instances.items()},
        "nets": {k: list(v) for k, v in design.nets.items()},
        "nc_pins": list(design.nc_pins),
    }


def _netlist_doc(board):
    pin_map = {}
    for net, members in board["nets"].items():
        for m in members:
            ref, _, pin = m.partition(".")
            if ref == "U1":
                pin_map[pin] = net
    return {"pin_map": {"U1": pin_map}, "nc_pins": list(board["nc_pins"]),
            "nets": board["nets"]}


def test_silicon_generation_from_template():
    facts = S.load_mcu_facts("STM32F103C8T6")
    board = _board_doc()
    spec = {
        "clock_requirements": {"sysclk_hz": 72_000_000,
                               "uart": [{"name": "USART1", "baud": 115200}]},
        "tasks": [{"name": "comm", "period_ms": 10, "wcet_ms": 2.0, "priority": 3}],
        "assumptions": [],
    }
    doc = S.build_silicon(board_doc=board, netlist_doc=_netlist_doc(board),
                          mcu_mpn="STM32F103C8T6", facts=facts,
                          firmware_spec=spec)
    assert doc["clock_tree"]["sysclk"]["hz"] == 72_000_000
    assert doc["clock_tree"]["buses"]["APB1"]["hz"] == 36_000_000
    tx = next(p for p in doc["pins"] if p["signal"] == "USART1_TX")
    assert tx["mcu_pin"] == "PA9" and tx["pin_no"] == "30"
    assert doc["dma"][0]["stream"] == "DMA1_Channel4"
    assert S.validate_silicon(doc, facts) == []
    assert S.check_pin_cross(board, _netlist_doc(board), doc, facts) == []
