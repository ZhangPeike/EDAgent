"""Task 5: vendored ST HAL/CMSIS subset is present, pinned and licensed."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
V = ROOT / "vendor"


def test_vendor_licenses_and_readme_present():
    assert (V / "README.md").exists()
    assert (V / "stm32/f1/LICENSE.md").exists()
    assert (V / "stm32/f1/License.md").exists()
    assert (V / "stm32/g4/LICENSE.md").exists()
    assert (V / "stm32/g4/LICENSE-cmsis.md").exists()
    assert (V / "cmsis/LICENSE").exists()


def test_vendor_contains_required_f1_files():
    f1 = V / "stm32/f1"
    for rel in ("Inc/stm32f1xx_hal.h", "Inc/stm32f1xx_hal_conf_template.h",
                "Src/stm32f1xx_hal.c", "Src/stm32f1xx_hal_gpio.c",
                "Src/stm32f1xx_hal_uart.c", "Src/stm32f1xx_hal_rcc.c",
                "Src/stm32f1xx_hal_dma.c", "Src/stm32f1xx_hal_cortex.c",
                "cmsis/Include/stm32f1xx.h", "cmsis/Include/stm32f103xb.h",
                "cmsis/Source/Templates/system_stm32f1xx.c",
                "cmsis/Source/Templates/gcc/startup_stm32f103xb.s"):
        assert (f1 / rel).exists(), rel
    assert (V / "cmsis/Core/Include/core_cm3.h").exists()


def test_vendor_contains_required_g4_files():
    g4 = V / "stm32/g4"
    for rel in ("Inc/stm32g4xx_hal.h", "Src/stm32g4xx_hal.c",
                "Src/stm32g4xx_hal_uart.c", "Src/stm32g4xx_hal_gpio.c",
                "cmsis/Include/stm32g4xx.h", "cmsis/Include/stm32g431xx.h",
                "cmsis/Source/Templates/system_stm32g4xx.c",
                "cmsis/Source/Templates/gcc/startup_stm32g431xx.s"):
        assert (g4 / rel).exists(), rel


def test_vendor_readme_pins_commits():
    text = (V / "README.md").read_text(encoding="utf-8")
    for sha in ("a56ee24aeeff053494f33c4e8fc9598cf569f0d0",
                "c8e9a4a4f16b6d2cb2a2083cbe5161025280fb22",
                "a6001282dfacfff57e9710250f15e4333b578865",
                "626ee412334a5ed2e5b320af5a8d77d69f03a558",
                "55b19837f5703e418ca37894d5745b1dc05e4c91"):
        assert sha in text
