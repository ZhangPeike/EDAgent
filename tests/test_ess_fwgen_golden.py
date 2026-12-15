"""Task 6: HAL drivers + firmware skeleton + CMake + shared test suite."""
from __future__ import annotations

from hwagent.ess.fwgen import generate_firmware
from hwagent.ess.targets.stm32 import Stm32Target
from test_ess_bspgen_golden import SILICON

SPEC = {
    "mcu": "STM32F103C8T6",
    "clock_requirements": {"sysclk_hz": 72_000_000,
                           "uart": [{"name": "USART1", "baud": 115200}]},
    "io": [{"signal": "LED1", "dir": "out"},
           {"signal": "BTN1", "dir": "in"},
           {"signal": "USART1_TX", "dir": "out"},
           {"signal": "USART1_RX", "dir": "in"}],
    "tasks": [{"name": "comm", "period_ms": 10, "wcet_ms": 2.0, "priority": 3},
              {"name": "ctrl", "period_ms": 100, "wcet_ms": 1.0, "priority": 5}],
    "state_machine": {"initial": "BOOT", "states": ["BOOT", "IDLE", "RUN", "FAULT"]},
    "protocols": [{"name": "log_uart", "kind": "uart",
                   "commands": ["PING", "LED ON", "LED OFF", "STATUS"]}],
}


def test_required_tree_and_hal_signatures():
    files = generate_firmware(SILICON, SPEC, Stm32Target())
    for path in ("firmware/CMakeLists.txt", "firmware/drivers/hal.h",
                 "firmware/app/main.c", "tests/fw/suite.yaml",
                 "firmware/app/fsm.c", "firmware/app/protocol.c",
                 "firmware/drivers/uart.c", "firmware/drivers/ringbuf.c"):
        assert path in files, path
    hal = files["firmware/drivers/hal.h"]
    for sig in ("hal_clock_init", "hal_gpio_write", "hal_uart_write",
                "hal_millis", "hal_dma_start"):
        assert sig in hal


def test_suite_lists_host_and_sim():
    files = generate_firmware(SILICON, SPEC, Stm32Target())
    suite = files["tests/fw/suite.yaml"]
    assert "host" in suite and "sim" in suite
    assert "T-IRQ-001" in suite


def test_cmake_has_target_and_host_builds():
    files = generate_firmware(SILICON, SPEC, Stm32Target())
    cmake = files["firmware/CMakeLists.txt"]
    assert "add_executable(firmware" in cmake
    assert "add_executable(fw_tests_host" in cmake
    assert "HWAGENT_SIM" in cmake


def test_only_business_placeholders():
    files = generate_firmware(SILICON, SPEC, Stm32Target())
    c = "\n".join(v for k, v in files.items() if k.endswith((".c", ".h")))
    assert "TODO: implement" not in c
    assert "TODO(business)" not in c  # skeleton is complete; no business TODO required


def test_no_dma_target_uses_polling_tx():
    silicon = {**SILICON, "dma": []}
    files = generate_firmware(silicon, SPEC, Stm32Target())
    hal = files["firmware/drivers/hal_stm32f1.c"]
    dma_h = files["firmware/bsp/dma.h"]
    assert "#define HWAGENT_HAS_DMA 0" in dma_h
    # DMA code is compiled out, polling TX is the active path.
    assert "#if HWAGENT_HAS_DMA" in hal
    assert "HAL_UART_Transmit(&huart1, s_tx" in hal
    assert "DMA1_Channel4" in hal  # present but guarded by HWAGENT_HAS_DMA


def test_render_is_byte_identical():
    a = generate_firmware(SILICON, SPEC, Stm32Target())
    b = generate_firmware(SILICON, SPEC, Stm32Target())
    assert a == b
