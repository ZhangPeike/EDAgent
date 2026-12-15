"""Task 10: F1 -> G4 migration diff + manual list."""
from __future__ import annotations

from pathlib import Path

from hwagent.ess.migration import plan_migration
from hwagent.ess.silicon import load_mcu_facts

EQ = Path("hardware-knowledge/components/mcu_equivalence/stm32f1_to_g4.yaml")

CURRENT = {
    "mcu": {"part": "STM32F103C8T6", "family": "stm32f1", "adapter": "stm32",
            "package": "LQFP-48", "core": "cortex-m3", "flash_kb": 64, "ram_kb": 20},
    "clock_tree": {
        "sysclk": {"hz": 72_000_000, "pll": {"mul": 9}},
        "buses": {"AHB": {"hz": 72_000_000, "prescaler": 1},
                  "APB1": {"hz": 36_000_000, "prescaler": 2},
                  "APB2": {"hz": 72_000_000, "prescaler": 1}},
        "flash_wait_states": 2,
    },
    "pins": [
        {"mcu_pin": "PA9", "pin_no": 30, "signal": "USART1_TX", "mode": "AF_PP", "net": "UART1_TX"},
        {"mcu_pin": "PA10", "pin_no": 31, "signal": "USART1_RX", "mode": "INPUT_FLOATING", "net": "UART1_RX"},
        {"mcu_pin": "PD0", "pin_no": 5, "signal": "OSC_IN", "mode": "INPUT_ANALOG", "net": "HSE_IN"},
        {"mcu_pin": "PD1", "pin_no": 6, "signal": "OSC_OUT", "mode": "AF_PP", "net": "HSE_OUT"},
        {"mcu_pin": "PC13", "pin_no": 2, "signal": "LED1", "mode": "OUTPUT_PP", "net": "LED_K"},
        {"mcu_pin": "PA0", "pin_no": 10, "signal": "BTN1", "mode": "INPUT_PULLUP", "net": "BTN1"},
        {"mcu_pin": "NRST", "pin_no": 7, "signal": "NRST", "mode": "RESET", "net": "NRST"},
        {"mcu_pin": "BOOT0", "pin_no": 44, "signal": "BOOT0", "mode": "INPUT_PULLDOWN", "net": "BOOT0"},
        {"mcu_pin": "PA13", "pin_no": 34, "signal": "SWDIO", "mode": "AF_PP", "net": "SWDIO"},
        {"mcu_pin": "PA14", "pin_no": 37, "signal": "SWCLK", "mode": "AF_PP", "net": "SWCLK"},
    ],
    "dma": [{"peripheral": "USART1_TX", "stream": "DMA1_Channel4",
             "irq": "DMA1_Channel4_IRQn", "priority": "high"}],
    "irq": [{"name": "USART1_IRQn", "vector": 37, "preempt": 3, "sub": 0},
            {"name": "SysTick", "preempt": 15, "sub": 0}],
    "rtos": {"kernel": "baremetal", "tasks": [
        {"name": "comm", "period_ms": 10, "wcet_ms": 2.0, "priority": 3}]},
    "sim_profiles": {"qemu": {"available": True, "machine": "stm32vldiscovery"}},
}


def _eq():
    from hwagent.knowledge import loader
    return loader.load_file(EQ)


def test_diff_reports_clock_pin_dma_and_manual_list():
    facts = load_mcu_facts("STM32G431CB")
    plan = plan_migration(CURRENT, "STM32G431CB", facts, _eq(),
                          {"tasks": []}, policy="preserve")
    cats = {d.category for d in plan.diff}
    assert {"clock", "pin", "dma"} <= cats
    assert any(u["item"] == "DMA/DMAMUX 请求映射" for u in plan.unsupported)
    assert plan.new_silicon["mcu"]["part"] == "STM32G431CB"
    assert plan.new_silicon["clock_tree"]["sysclk"]["hz"] == 72_000_000
    hse = next(p for p in plan.new_silicon["pins"] if p["signal"] == "OSC_IN")
    assert hse["mcu_pin"] == "PF0"
    assert plan.new_silicon["sim_profiles"]["qemu"]["available"] is False


def test_max_policy_targets_170mhz():
    facts = load_mcu_facts("STM32G431CB")
    plan = plan_migration(CURRENT, "STM32G431CB", facts, _eq(),
                          {"tasks": []}, policy="max")
    assert plan.new_silicon["clock_tree"]["sysclk"]["hz"] == 170_000_000


def test_migrated_g4_pin_numbers_are_correct():
    facts = load_mcu_facts("STM32G431CB")
    plan = plan_migration(CURRENT, "STM32G431CB", facts, _eq(), {"tasks": []})
    pins = {p["signal"]: p for p in plan.new_silicon["pins"]}
    assert (pins["BTN1"]["mcu_pin"], pins["BTN1"]["pin_no"]) == ("PA0", "8")
    assert (pins["SWDIO"]["mcu_pin"], pins["SWDIO"]["pin_no"]) == ("PA13", "37")
    assert (pins["SWCLK"]["mcu_pin"], pins["SWCLK"]["pin_no"]) == ("PA14", "38")
    assert (pins["BOOT0"]["mcu_pin"], pins["BOOT0"]["pin_no"]) == ("PB8", "45")
    assert (pins["NRST"]["mcu_pin"], pins["NRST"]["pin_no"]) == ("PG10", "7")
    assert plan.new_silicon["provenance"]["generator"] == "hwagent fw migrate"


def test_unsupported_items_are_visible():
    facts = load_mcu_facts("STM32G431CB")
    plan = plan_migration(CURRENT, "STM32G431CB", facts, _eq(), {"tasks": []})
    items = {u["item"] for u in plan.unsupported}
    assert any("仿真" in i for i in items)
    assert any("等待周期" in i or "G4" in i for i in items)
