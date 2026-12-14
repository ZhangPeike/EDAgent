"""Task 2: STM32 MCU/equivalence knowledge artifacts."""
from __future__ import annotations

from pathlib import Path

import pytest

from hwagent.knowledge import loader

ROOT = Path(__file__).resolve().parents[1]
MCU = ROOT / "hardware-knowledge/components/mcu"
EQ = ROOT / "hardware-knowledge/components/mcu_equivalence"


def _load(p: Path) -> dict:
    return loader.load_file(p)


def test_f103_knowledge_valid_and_executable():
    doc = _load(MCU / "stm32f103c8t6.yaml")
    loader.validate_doc(doc, "knowledge")
    assert loader.is_executable(doc, "knowledge")
    assert doc["source"]["evidence"] == "datasheet-backed"
    pins = doc["pins"]
    assert pins["30"]["port"] == "PA9"
    assert pins["31"]["port"] == "PA10"
    assert pins["34"]["port"] == "PA13"
    assert pins["37"]["port"] == "PA14"
    assert pins["44"]["port"] == "BOOT0"
    assert pins["5"]["port"] == "PD0" and pins["6"]["port"] == "PD1"
    assert len(pins) == 48


def test_g431_knowledge_valid():
    doc = _load(MCU / "stm32g431cb.yaml")
    loader.validate_doc(doc, "knowledge")
    assert doc["flash_kb"] == 128 and doc["ram_kb"] == 32
    pins = doc["pins"]
    assert pins["31"]["port"] == "PA9"
    assert pins["37"]["port"] == "PA13"
    assert pins["5"]["port"] == "PF0" and pins["6"]["port"] == "PF1"
    assert pins["45"]["port"] == "PB8"


def test_equivalence_has_unsupported_list():
    doc = _load(EQ / "stm32f1_to_g4.yaml")
    loader.validate_doc(doc, "knowledge")
    assert doc["from_family"] == "stm32f1" and doc["to_family"] == "stm32g4"
    items = {u["item"] for u in doc["unsupported"]}
    assert any("DMA" in i for i in items)
    assert doc["mappings"]["HSE_IN"]["to_pin"] == "PF0"


def test_mcu_dir_is_discovered_by_validate_paths():
    results = loader.validate_paths([str(MCU)])
    assert results and all(r["valid"] for r in results)
