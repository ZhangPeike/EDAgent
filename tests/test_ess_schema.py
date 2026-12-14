"""Task 1: ESS document contracts, schemas and project artifacts."""
from __future__ import annotations

import pytest

from hwagent.ess.spec import derive_firmware_spec, validate_firmware_spec
from hwagent.errors import SchemaError
from hwagent.knowledge import loader
from hwagent.project import Project


def test_project_paths_include_ess_artifacts(tmp_path):
    p = Project.create(tmp_path / "p", "p", "x")
    assert p.path("silicon") == p.root / "silicon.yaml"
    assert p.path("firmware_spec") == p.root / "firmware-spec.json"
    assert p.path("migration") == p.root / "migration.json"
    assert p.path("ess") == p.root / "ess.json"
    assert (p.root / "firmware").is_dir()


def test_silicon_kind_is_registered():
    assert loader.KIND_TO_SCHEMA["silicon"] == "silicon"
    assert loader.detect_kind({"kind": "silicon"}) == "silicon"
    assert loader.KIND_TO_SCHEMA["firmware-spec"] == "firmware-spec"
    assert loader.detect_kind({"kind": "firmware-spec"}) == "firmware-spec"


def test_derive_firmware_spec_is_valid():
    board = {
        "instances": {
            "U1": {
                "kind": "mcu", "mpn": "STM32F103C8T6",
                "signals": {
                    "30": {"signal": "USART1_TX", "net": "UART1_TX",
                           "mode": "AF_PP", "alternate": "USART1",
                           "mcu_pin": "PA9"},
                    "2": {"signal": "LED1", "net": "LED_K",
                          "mode": "OUTPUT_PP", "mcu_pin": "PC13"},
                },
            }
        },
        "nets": {"UART1_TX": ["U1.30", "J2.2"]},
    }
    doc = derive_firmware_spec(board_doc=board, mcu_mpn="STM32F103C8T6")
    validate_firmware_spec(doc)
    assert doc["kind"] == "firmware-spec"
    assert doc["clock_requirements"]["sysclk_hz"] == 72_000_000
    tx = next(io for io in doc["io"] if io["signal"] == "USART1_TX")
    assert tx["dir"] == "out" and tx["peripheral"] == "USART1"
    assert doc["protocols"][0]["name"] == "log_uart"
    assert len(doc["test_plan"]) == 5


def test_derive_requires_exactly_one_mcu():
    board = {"instances": {"R1": {"kind": "resistor"}}, "nets": {}}
    with pytest.raises(SchemaError, match="MCU"):
        derive_firmware_spec(board_doc=board)


def test_unknown_extra_is_rejected():
    board = {"instances": {"U1": {"kind": "mcu", "mpn": "STM32F103C8T6",
                                  "signals": {"2": {"signal": "LED1",
                                                    "mode": "OUTPUT_PP",
                                                    "net": "LED_K"}}}},
             "nets": {}}
    doc = derive_firmware_spec(board_doc=board, mcu_mpn="STM32F103C8T6")
    validate_firmware_spec(doc)
    doc["unexpected"] = True
    with pytest.raises(SchemaError):
        validate_firmware_spec(doc)


def test_silicon_document_validates():
    doc = {
        "schema_version": 1, "kind": "silicon",
        "mcu": {"part": "STM32F103C8T6", "family": "stm32f1",
                "adapter": "stm32", "package": "LQFP-48", "core": "cortex-m3"},
        "clock_tree": {"sources": {"hse": {"hz": 8_000_000}},
                       "sysclk": {"hz": 72_000_000},
                       "buses": {"APB1": {"hz": 36_000_000}},
                       "flash_wait_states": 2},
        "pins": [{"mcu_pin": "PA9", "pin_no": 30, "signal": "USART1_TX",
                  "mode": "AF_PP", "net": "UART1_TX"}],
        "dma": [], "irq": [],
        "rtos": {"kernel": "baremetal", "tasks": []},
    }
    assert loader.validate_doc(doc, "silicon") is True


def test_silicon_rejects_bad_pin_mode_type():
    doc = {
        "schema_version": 1, "kind": "silicon",
        "mcu": {"part": "X", "family": "stm32f1", "adapter": "stm32",
                "package": "LQFP-48", "core": "cortex-m3"},
        "clock_tree": {"sources": {}, "sysclk": {"hz": 1},
                       "buses": {}, "flash_wait_states": 0},
        "pins": [{"mcu_pin": "PA9", "pin_no": 30, "signal": "TX",
                  "mode": "AF_PP"}],
        "dma": [], "irq": [], "rtos": {"kernel": "baremetal", "tasks": []},
    }
    with pytest.raises(SchemaError):
        loader.validate_doc(doc, "silicon")
