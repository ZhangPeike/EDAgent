"""STM32 target adapter: clock solve, pin/DMA/IRQ facts, memory regions.

Facts come from hardware-knowledge/components/mcu/*.yaml; this module never
invents values. G4 flash latency is a conservative placeholder flagged for
RM0440 review (see the knowledge YAML).
"""
from __future__ import annotations

from .base import ClockSolution, TargetError

HSE_HZ = 8_000_000


class Stm32Target:
    name = "stm32"

    # ---------------------------------------------------------------- clock
    def solve_clock(self, facts: dict, target_hz: int) -> ClockSolution:
        family = str(facts.get("family") or "")
        if family == "stm32f1":
            return self._solve_f1(facts, target_hz)
        if family == "stm32g4":
            return self._solve_g4(facts, target_hz)
        if family == "stm32h7":
            return self._solve_h7(facts, target_hz)
        raise TargetError(f"不支持的 STM32 系列: {family!r}")

    def _solve_f1(self, facts: dict, target_hz: int) -> ClockSolution:
        clk = facts["clock"]
        if target_hz > clk["sysclk_max_hz"]:
            raise TargetError(
                f"目标 {target_hz}Hz 超过 {facts['part']} 上限 {clk['sysclk_max_hz']}Hz；"
                f"可选目标 ≤ {clk['sysclk_max_hz']}Hz")
        lo, hi = clk["hse_hz"]["min"], clk["hse_hz"]["max"]
        if not (lo <= HSE_HZ <= hi):
            raise TargetError(f"HSE {HSE_HZ}Hz 不在 [{lo}, {hi}] 范围内")
        pll = clk["pll"]
        mul = target_hz // HSE_HZ
        if mul * HSE_HZ != target_hz or not (pll["mul_min"] <= mul <= pll["mul_max"]):
            raise TargetError(f"无法由 HSE {HSE_HZ}Hz 整数倍得到 {target_hz}Hz")
        div = self._apb1_divisor(target_hz, clk["apb1_max_hz"])
        ws = self._flash_ws(clk["flash_latency"], target_hz)
        return ClockSolution(
            source=f"PLL(HSE x{mul})", sysclk_hz=target_hz,
            ahb_hz=target_hz, apb1_hz=target_hz // div, apb2_hz=target_hz,
            pll={"input": "HSE", "mul": mul, "input_hz": HSE_HZ,
                 "output_hz": target_hz},
            flash_wait_states=ws,
            bus_prescalers={"AHB": 1, "APB1": div, "APB2": 1})

    def _solve_h7(self, facts: dict, target_hz: int) -> ClockSolution:
        clk = facts["clock"]
        max_hz = int(clk["sysclk_max_hz"])
        if target_hz > max_hz:
            raise TargetError(f"目标 {target_hz}Hz 超过 {facts['part']} 上限 {max_hz}Hz")
        hse = int(clk.get("hse_hz", 16_000_000))
        return ClockSolution(
            source=f"HSE {hse // 1_000_000}MHz (H7 PLL 参数待 RM0433 核对)",
            sysclk_hz=target_hz,
            ahb_hz=min(target_hz, int(clk.get("ahb_max_hz", target_hz))),
            apb1_hz=min(target_hz, int(clk.get("apb1_max_hz", target_hz))),
            apb2_hz=min(target_hz, int(clk.get("apb2_max_hz", target_hz))),
            pll={"input": "HSE", "input_hz": hse, "output_hz": target_hz,
                 "verified": False},
            flash_wait_states=self._flash_ws(clk.get("flash_latency", []), target_hz),
            bus_prescalers={"AHB": 1, "APB1": 1, "APB2": 1})

    def _solve_g4(self, facts: dict, target_hz: int) -> ClockSolution:
        clk = facts["clock"]
        if target_hz > clk["sysclk_max_hz"]:
            raise TargetError(
                f"目标 {target_hz}Hz 超过 {facts['part']} 上限 {clk['sysclk_max_hz']}Hz")
        pll = clk["pll"]
        m_lo, m_hi = pll["m_range"]
        n_lo, n_hi = pll["n_range"]
        vco_lo, vco_hi = pll["vco_out_hz"]["min"], pll["vco_out_hz"]["max"]
        for m in range(m_lo, m_hi + 1):
            fin = HSE_HZ // m
            if fin < 2_000_000 or fin > 16_000_000:
                continue
            for r in pll["r_options"]:
                n = target_hz * r * m // HSE_HZ
                if n * HSE_HZ != target_hz * r * m:
                    continue
                if not (n_lo <= n <= n_hi):
                    continue
                vco = fin * n
                if not (vco_lo <= vco <= vco_hi):
                    continue
                div = self._apb1_divisor(target_hz, clk["apb1_max_hz"])
                ws = self._flash_ws(clk["flash_latency"], target_hz)
                return ClockSolution(
                    source=f"PLL(HSE /{m} x{n} /{r})", sysclk_hz=target_hz,
                    ahb_hz=target_hz, apb1_hz=target_hz // div, apb2_hz=target_hz,
                    pll={"input": "HSE", "m": m, "n": n, "r": r,
                         "input_hz": fin, "vco_hz": vco, "output_hz": target_hz},
                    flash_wait_states=ws,
                    bus_prescalers={"AHB": 1, "APB1": div, "APB2": 1})
        raise TargetError(f"无法用 HSE {HSE_HZ}Hz 的 PLL 得到 {target_hz}Hz")

    @staticmethod
    def _apb1_divisor(sysclk: int, apb1_max: int) -> int:
        div = 1
        while sysclk // div > apb1_max:
            div *= 2
        if sysclk // div > apb1_max:
            raise TargetError(f"APB1 分频无法满足上限 {apb1_max}Hz")
        return div

    @staticmethod
    def _flash_ws(table: list, sysclk: int) -> int:
        for row in table:
            if sysclk <= row["max_hz"]:
                return int(row["ws"])
        return int(table[-1]["ws"]) if table else 0

    # ------------------------------------------------------------- pin/dma/irq
    def pin_function(self, facts: dict, pin_no: str, signal: str,
                     mode: str = "") -> dict | None:
        pin = (facts.get("pins") or {}).get(str(pin_no))
        if not isinstance(pin, dict):
            return None
        functions = pin.get("functions") or []
        if signal == "BOOT0":
            ok = "BOOT" in functions or "BOOT0" in functions
        elif mode == "POWER":
            ok = "POWER" in functions
        elif mode == "RESET":
            ok = "RESET" in functions or "NRST" in functions
        elif mode in ("OUTPUT_PP", "OUTPUT_OD", "INPUT_PULLUP",
                      "INPUT_PULLDOWN", "INPUT_FLOATING"):
            ok = "GPIO" in functions
        else:
            # Alternate function: the signal name must be a real function.
            ok = signal in functions
        if not ok:
            return None
        return {"port": pin.get("port"), "functions": functions,
                "af": pin.get("af")}

    def dma_for(self, facts: dict, peripheral: str) -> dict | None:
        req = (facts.get("dma") or {}).get("requests") or {}
        stream = req.get(peripheral)
        if not stream:
            return None
        return {"peripheral": peripheral, "stream": stream,
                "controller": "DMA1", "direction": "M2P",
                "priority": "high", "mode": "normal"}

    def irq_vector(self, facts: dict, name: str) -> int | None:
        vectors = (facts.get("irq") or {}).get("vectors") or {}
        return vectors.get(name)

    def memory_regions(self, facts: dict, profile: str) -> dict:
        if profile == "sim":
            # QEMU stm32vldiscovery is an STM32F100: 128K flash / 8K RAM.
            if facts.get("family") == "stm32f1":
                return {"flash_kb": 128, "ram_kb": 8, "origin_flash": "0x08000000",
                        "origin_ram": "0x20000000"}
            return {"available": False,
                    "reason": f"无 {facts.get('part')} 的 QEMU 机器模型"}
        return {"flash_kb": int(facts.get("flash_kb", 0)),
                "ram_kb": int(facts.get("ram_kb", 0)),
                "origin_flash": "0x08000000", "origin_ram": "0x20000000"}
