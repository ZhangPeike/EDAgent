"""Task 3: STM32 clock solver + silicon validation."""
from __future__ import annotations

import copy

import pytest

from hwagent.errors import DesignError
from hwagent.ess import silicon as S

FACTS = {
    "part": "STM32F103C8T6", "family": "stm32f1", "package": "LQFP-48",
    "core": "cortex-m3", "flash_kb": 64, "ram_kb": 20,
    "clock": {
        "hse_hz": {"min": 4_000_000, "max": 16_000_000},
        "sysclk_max_hz": 72_000_000, "ahb_max_hz": 72_000_000,
        "apb1_max_hz": 36_000_000, "apb2_max_hz": 72_000_000,
        "pll": {"source": "HSE", "mul_min": 2, "mul_max": 16},
        "flash_latency": [{"max_hz": 24_000_000, "ws": 0},
                          {"max_hz": 48_000_000, "ws": 1},
                          {"max_hz": 72_000_000, "ws": 2}],
    },
    "pins": {
        "1": {"port": "VBAT", "functions": ["POWER"]},
        "2": {"port": "PC13", "functions": ["GPIO", "RTC_TAMPER"]},
        "3": {"port": "PC14", "functions": ["GPIO", "OSC32_IN"]},
        "4": {"port": "PC15", "functions": ["GPIO", "OSC32_OUT"]},
        "11": {"port": "PA1", "functions": ["GPIO"]},
        "12": {"port": "PA2", "functions": ["GPIO"]},
        "5": {"port": "PD0", "functions": ["GPIO", "OSC_IN"], "af": "HSE"},
        "6": {"port": "PD1", "functions": ["GPIO", "OSC_OUT"], "af": "HSE"},
        "7": {"port": "NRST", "functions": ["RESET"]},
        "8": {"port": "VSSA", "functions": ["POWER"]},
        "9": {"port": "VDDA", "functions": ["POWER"]},
        "10": {"port": "PA0", "functions": ["GPIO", "ADC12_IN0"]},
        "23": {"port": "VSS", "functions": ["POWER"]},
        "24": {"port": "VDD", "functions": ["POWER"]},
        "30": {"port": "PA9", "functions": ["GPIO", "USART1_TX"], "af": "USART1"},
        "31": {"port": "PA10", "functions": ["GPIO", "USART1_RX"], "af": "USART1"},
        "34": {"port": "PA13", "functions": ["GPIO", "SWDIO"], "af": "SYS"},
        "35": {"port": "VSS", "functions": ["POWER"]},
        "36": {"port": "VDD", "functions": ["POWER"]},
        "37": {"port": "PA14", "functions": ["GPIO", "SWCLK"], "af": "SYS"},
        "44": {"port": "BOOT0", "functions": ["BOOT"]},
        "47": {"port": "VSS", "functions": ["POWER"]},
        "48": {"port": "VDD", "functions": ["POWER"]},
    },
    "dma": {"controllers": ["DMA1"],
            "channels": ["DMA1_Channel4"],
            "requests": {"USART1_TX": "DMA1_Channel4"}},
    "irq": {"vectors": {"USART1_IRQn": 37, "DMA1_Channel4_IRQn": 14}},
}

SPEC = {
    "clock_requirements": {"sysclk_hz": 72_000_000,
                           "uart": [{"name": "USART1", "baud": 115200}]},
    "tasks": [{"name": "comm", "period_ms": 10, "wcet_ms": 2.0, "priority": 3}],
    "assumptions": [],
}


def _board():
    return {
        "instances": {"U1": {
            "kind": "mcu", "mpn": "STM32F103C8T6",
            "signals": {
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
            },
        }},
        "nc_pins": ["U1.3", "U1.4", "U1.11", "U1.12"],
    }


def _netlist():
    sig = _board()["instances"]["U1"]["signals"]
    pin_map = {p: s["net"] for p, s in sig.items()}
    return {"pin_map": {"U1": pin_map}, "nc_pins": ["U1.1", "U1.3", "U1.4"]}


def test_clock_f103_72mhz():
    c = S.solve_clock(FACTS, 72_000_000)
    assert c["sysclk"]["hz"] == 72_000_000
    assert c["sysclk"]["pll"]["mul"] == 9
    assert c["buses"]["APB1"] == {"hz": 36_000_000, "prescaler": 2}
    assert c["flash_wait_states"] == 2


def test_clock_rejects_overclock():
    with pytest.raises(DesignError, match="72"):
        S.solve_clock(FACTS, 100_000_000)


def test_clock_apb1_stays_within_limit():
    f = copy.deepcopy(FACTS)
    f["clock"]["apb1_max_hz"] = 18_000_000
    c = S.solve_clock(f, 72_000_000)
    assert c["buses"]["APB1"]["hz"] <= 18_000_000
    assert c["buses"]["APB1"]["prescaler"] == 4


def test_clock_rejects_non_integer_pll():
    with pytest.raises(DesignError):
        S.solve_clock(FACTS, 70_000_000)


def test_build_silicon_reference():
    doc = S.build_silicon(board_doc=_board(), netlist_doc=_netlist(),
                          mcu_mpn="STM32F103C8T6", facts=FACTS,
                          firmware_spec=SPEC)
    assert doc["mcu"]["part"] == "STM32F103C8T6"
    assert doc["clock_tree"]["sysclk"]["hz"] == 72_000_000
    tx = next(p for p in doc["pins"] if p["signal"] == "USART1_TX")
    assert tx["mcu_pin"] == "PA9" and tx["pin_no"] == "30"
    assert doc["dma"][0]["stream"] == "DMA1_Channel4"
    assert doc["irq"][0]["name"] == "USART1_IRQn"
    assert doc["sim_profiles"]["qemu"]["machine"] == "stm32vldiscovery"
    assert S.validate_silicon(doc, FACTS) == []


def test_build_silicon_detects_net_mismatch():
    board = _board()
    board["instances"]["U1"]["signals"]["30"]["net"] = "WRONG"
    with pytest.raises(DesignError, match="不一致"):
        S.build_silicon(board_doc=board, netlist_doc=_netlist(),
                        mcu_mpn="STM32F103C8T6", facts=FACTS,
                        firmware_spec=SPEC)


def test_missing_nc_pins_fail_closed():
    board = _board()
    board["nc_pins"] = []
    with pytest.raises(DesignError, match="nc_pins"):
        S.build_silicon(board_doc=board, netlist_doc=_netlist(),
                        mcu_mpn="STM32F103C8T6", facts=FACTS,
                        firmware_spec=SPEC)


def test_dma_conflict_detected():
    doc = {"dma": [{"peripheral": "USART1_TX", "stream": "DMA1_Channel4"},
                   {"peripheral": "SPI1_TX", "stream": "DMA1_Channel4"}],
           "irq": []}
    assert any("DMA" in e for e in S.check_dma_irq(doc, FACTS))


def test_irq_duplicate_detected():
    doc = {"dma": [], "irq": [{"name": "USART1_IRQn", "preempt": 3},
                              {"name": "USART1_IRQn", "preempt": 4}]}
    assert any("IRQ" in e for e in S.check_dma_irq(doc, FACTS))


def test_pin_cross_check_reports_mismatch():
    silicon = {"pins": [{"mcu_pin": "PA9", "pin_no": "30",
                         "signal": "USART1_TX", "net": "WRONG"}]}
    errs = S.check_pin_cross(_board(), _netlist(), silicon, FACTS)
    assert errs and "WRONG" in errs[0]
