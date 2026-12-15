"""Task 5: HAL-shaped BSP generation (deterministic, no register headers)."""
from __future__ import annotations

from hwagent.ess.bspgen import generate_bsp
from hwagent.ess.targets.stm32 import Stm32Target

SILICON = {
    "mcu": {"part": "STM32F103C8T6", "family": "stm32f1", "adapter": "stm32",
            "package": "LQFP-48", "core": "cortex-m3", "flash_kb": 64, "ram_kb": 20},
    "clock_tree": {"sysclk": {"hz": 72_000_000, "pll": {"mul": 9}},
                   "buses": {"AHB": {"prescaler": 1}, "APB1": {"prescaler": 2},
                             "APB2": {"prescaler": 1}},
                   "flash_wait_states": 2},
    "pins": [
        {"mcu_pin": "PA9", "pin_no": 30, "signal": "USART1_TX", "mode": "AF_PP", "alternate": "USART1"},
        {"mcu_pin": "PA10", "pin_no": 31, "signal": "USART1_RX", "mode": "INPUT_FLOATING", "alternate": "USART1"},
        {"mcu_pin": "PC13", "pin_no": 2, "signal": "LED1", "mode": "OUTPUT_PP", "init": "LOW"},
        {"mcu_pin": "PA0", "pin_no": 10, "signal": "BTN1", "mode": "INPUT_PULLUP"},
    ],
    "dma": [{"peripheral": "USART1_TX", "stream": "DMA1_Channel4",
             "direction": "M2P", "priority": "high", "irq": "DMA1_Channel4_IRQn"}],
    "irq": [{"name": "USART1_IRQn", "vector": 37, "preempt": 3, "sub": 0},
            {"name": "DMA1_Channel4_IRQn", "vector": 14, "preempt": 2, "sub": 0},
            {"name": "SysTick", "preempt": 15, "sub": 0}],
    "rtos": {"kernel": "baremetal", "tasks": []},
}


def test_clock_uses_hal_and_exact_pll():
    files = generate_bsp(SILICON, Stm32Target(), "target")
    clock = files["firmware/bsp/clock.c"]
    assert "HAL_RCC_OscConfig" in clock
    assert "RCC_OSCILLATORTYPE_HSE" in clock
    assert "RCC_PLL_MUL9" in clock
    assert "FLASH_LATENCY_2" in clock
    assert "HAL_RCC_ClockConfig" in clock


def test_hal_conf_enables_required_modules():
    files = generate_bsp(SILICON, Stm32Target(), "target")
    conf = files["firmware/stm32f1xx_hal_conf.h"]
    for m in ("HAL_RCC_MODULE_ENABLED", "HAL_GPIO_MODULE_ENABLED",
              "HAL_UART_MODULE_ENABLED", "HAL_DMA_MODULE_ENABLED",
              "HAL_CORTEX_MODULE_ENABLED"):
        assert m in conf
    assert "HSE_VALUE 8000000U" in conf


def test_linker_memory_target_and_sim():
    files = generate_bsp(SILICON, Stm32Target(), "target")
    assert "LENGTH = 64K" in files["firmware/link/target.ld"]
    assert "LENGTH = 20K" in files["firmware/link/target.ld"]
    assert "LENGTH = 8K" in files["firmware/link/sim.ld"]


def test_sim_disables_dma():
    files = generate_bsp(SILICON, Stm32Target(), "sim")
    assert "DMA_DISABLED_IN_SIM" in files["firmware/bsp/dma.c"]
    assert "HSI" in files["firmware/bsp/clock.c"]


def test_gpio_only_enables_used_ports():
    files = generate_bsp(SILICON, Stm32Target(), "target")
    gpio = files["firmware/bsp/gpio.c"]
    assert "__HAL_RCC_GPIOA_CLK_ENABLE()" in gpio
    assert "__HAL_RCC_GPIOC_CLK_ENABLE()" in gpio
    assert "__HAL_RCC_GPIOB_CLK_ENABLE()" not in gpio


def test_irq_handlers_are_uart_and_dma():
    files = generate_bsp(SILICON, Stm32Target(), "target")
    irq = files["firmware/bsp/irq.c"]
    assert "USART1_IRQHandler" in irq and "HAL_UART_IRQHandler(&huart1)" in irq
    assert "DMA1_Channel4_IRQHandler" in irq and "HAL_DMA_IRQHandler(&hdma_usart1_tx)" in irq


def test_render_is_byte_identical():
    a = generate_bsp(SILICON, Stm32Target(), "target")
    b = generate_bsp(SILICON, Stm32Target(), "target")
    assert a == b
