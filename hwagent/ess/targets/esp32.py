"""ESP32 (ESP-IDF) target adapter — E2 second target.

Generates an ESP-IDF project skeleton; build is gated on `idf.py` and reported
unverified when the toolchain is absent.
"""
from __future__ import annotations

from .base import ClockSolution, TargetError


class Esp32Target:
    name = "esp32"

    def solve_clock(self, facts: dict, target_hz: int) -> ClockSolution:
        clk = facts.get("clock") or {}
        max_hz = int(clk.get("sysclk_max_hz", 240_000_000))
        if target_hz <= 0 or target_hz > max_hz:
            raise TargetError(
                f"目标 {target_hz}Hz 超出 {facts.get('part')} 上限 {max_hz}Hz")
        return ClockSolution(
            source="ESP32 PLL", sysclk_hz=target_hz,
            ahb_hz=target_hz, apb1_hz=min(target_hz, int(clk.get("apb_max_hz", 80_000_000))),
            apb2_hz=target_hz,
            pll={"input": "XTAL", "input_hz": int(clk.get("xtal_hz", 40_000_000)),
                 "output_hz": target_hz},
            flash_wait_states=0,
            bus_prescalers={"AHB": 1, "APB1": 1, "APB2": 1})

    def pin_function(self, facts: dict, pin_no: str, signal: str,
                     mode: str = "") -> dict | None:
        pin = (facts.get("pins") or {}).get(str(pin_no))
        if not isinstance(pin, dict):
            return None
        functions = pin.get("functions") or []
        if signal in functions or "GPIO" in functions or mode == "POWER":
            return {"port": pin.get("port"), "functions": functions, "af": None}
        return None

    def dma_for(self, facts: dict, peripheral: str) -> dict | None:
        # ESP-IDF driver owns GDMA; no explicit DMA channel mapping here.
        return None

    def irq_vector(self, facts: dict, name: str) -> int | None:
        return None

    def memory_regions(self, facts: dict, profile: str) -> dict:
        if profile == "sim":
            return {"available": False,
                    "reason": "无 ESP32 的 QEMU 机器模型（qemu-system-xtensa 未安装）"}
        return {"flash_kb": int(facts.get("flash_kb", 0)),
                "ram_kb": int(facts.get("ram_kb", 0)),
                "origin_flash": "0x1000", "origin_ram": "0x3FFB0000"}
