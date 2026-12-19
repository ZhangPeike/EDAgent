"""Zephyr target adapter (E3): devicetree/CONFIG generation, ARM or RISC-V."""
from __future__ import annotations

from .base import ClockSolution, TargetError
from .stm32 import Stm32Target
from .esp32 import Esp32Target


class ZephyrTarget:
    name = "zephyr"

    def _native(self, facts: dict):
        fam = str(facts.get("family") or "")
        if fam.startswith("stm32"):
            return Stm32Target()
        if fam in ("esp32", "esp32c3"):
            return Esp32Target()
        return None

    def solve_clock(self, facts: dict, target_hz: int) -> ClockSolution:
        clk = facts.get("clock") or {}
        max_hz = int(clk.get("sysclk_max_hz") or 0)
        if max_hz and target_hz > max_hz:
            raise TargetError(
                f"目标 {target_hz}Hz 超出 {facts.get('part')} 上限 {max_hz}Hz")
        if max_hz and self._native(facts) is not None and str(facts.get("family")).startswith("stm32"):
            # Reuse the STM32 clock tree solver for the MCU side.
            sol = Stm32Target().solve_clock(facts, target_hz)
            return ClockSolution(
                source=f"Zephyr/STM32 {sol.source}", sysclk_hz=sol.sysclk_hz,
                ahb_hz=sol.ahb_hz, apb1_hz=sol.apb1_hz, apb2_hz=sol.apb2_hz,
                pll=sol.pll, flash_wait_states=sol.flash_wait_states,
                bus_prescalers=sol.bus_prescalers)
        return ClockSolution(
            source="Zephyr/newlib-nano (soc default)", sysclk_hz=target_hz,
            ahb_hz=target_hz, apb1_hz=target_hz, apb2_hz=target_hz,
            pll={"input": "XTAL", "output_hz": target_hz},
            flash_wait_states=0,
            bus_prescalers={"AHB": 1, "APB1": 1, "APB2": 1})

    def pin_function(self, facts: dict, pin_no: str, signal: str,
                     mode: str = "") -> dict | None:
        native = self._native(facts)
        if native is not None:
            return native.pin_function(facts, pin_no, signal, mode)
        pin = (facts.get("pins") or {}).get(str(pin_no))
        if not isinstance(pin, dict):
            return None
        functions = pin.get("functions") or []
        if signal in functions or "GPIO" in functions or mode == "POWER":
            return {"port": pin.get("port"), "functions": functions, "af": None}
        return None

    def dma_for(self, facts: dict, peripheral: str) -> dict | None:
        # Zephyr/DTS owns DMA mapping; not generated here.
        return None

    def irq_vector(self, facts: dict, name: str) -> int | None:
        return None

    def memory_regions(self, facts: dict, profile: str) -> dict:
        if profile == "sim":
            return {"available": False,
                    "reason": f"无 {facts.get('part')} 的 Zephyr/QEMU 仿真配置（west/QEMU 未安装）"}
        return {"flash_kb": int(facts.get("flash_kb", 0)),
                "ram_kb": int(facts.get("ram_kb", 0)),
                "origin_flash": "0x0", "origin_ram": "0x0"}
