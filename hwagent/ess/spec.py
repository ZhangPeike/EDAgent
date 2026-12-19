"""Firmware specification: validation + deterministic derivation.

The spec is the only LLM/human input to firmware generation. It contains no
free-form code — only tasks, IO bindings, state machine and protocol fields.
"""
from __future__ import annotations

from pathlib import Path

from ..errors import SchemaError
from ..knowledge import loader

_DIRS = {
    "OUTPUT_PP": "out",
    "OUTPUT_OD": "out",
    "AF_PP": "out",
    "AF_OD": "out",
    "INPUT_PULLUP": "in",
    "INPUT_PULLDOWN": "in",
    "INPUT_FLOATING": "in",
    "INPUT_ANALOG": "in",
}


def validate_firmware_spec(doc: dict) -> None:
    """Validate against firmware-spec.json (kind must be firmware-spec)."""
    loader.validate_doc(doc, "firmware-spec")


def load_firmware_spec(path: str | Path) -> dict:
    doc = loader.load_file(path)
    if not isinstance(doc, dict):
        raise SchemaError(f"{path} 不是映射")
    validate_firmware_spec(doc)
    return doc


def find_mcu(board_doc: dict) -> tuple[str, dict]:
    """Return (ref, instance) for the single MCU on the board."""
    found = []
    for ref, inst in (board_doc.get("instances") or {}).items():
        if not isinstance(inst, dict):
            continue
        if inst.get("kind") == "mcu" or str(inst.get("mpn", "")).upper().startswith(("STM32", "ESP32")):
            found.append((ref, inst))
    if len(found) != 1:
        raise SchemaError(
            f"固件规格需要恰好一个 MCU，板上找到 {len(found)} 个")
    return found[0]


def _io_from_signals(ref: str, inst: dict) -> list[dict]:
    out: list[dict] = []
    for pin_no, sig in sorted((inst.get("signals") or {}).items(),
                              key=lambda kv: str(kv[0])):
        if not isinstance(sig, dict):
            continue
        mode = str(sig.get("mode") or "")
        out.append({
            "signal": sig.get("signal") or f"GPIO_{pin_no}",
            "dir": _DIRS.get(mode, "io"),
            "pin": sig.get("mcu_pin") or "",
            "net": sig.get("net") or "",
            **({"peripheral": sig["alternate"]} if sig.get("alternate") else {}),
        })
    return out


def _family_from_mpn(mpn: str) -> str:
    m = (mpn or "").upper()
    if m.startswith("ESP32"):
        return "esp32"
    if "STM32G4" in m:
        return "stm32g4"
    if "STM32F1" in m:
        return "stm32f1"
    if "STM32H7" in m:
        return "stm32h7"
    return "stm32f1"


def derive_firmware_spec(*, board_doc: dict, mcu_mpn: str | None = None,
                         clock_hz: int = 72_000_000,
                         uart_baud: int | None = None,
                         family: str | None = None) -> dict:
    """Deterministically derive a firmware spec from the board model.

    No model, no free-form code. Every value comes from board.yaml.
    """
    ref, inst = find_mcu(board_doc)
    mpn = mcu_mpn or inst.get("mpn") or ""
    io = _io_from_signals(ref, inst)
    has_uart = any(str(s.get("peripheral") or "").startswith(("USART", "UART")) for s in io)
    if uart_baud is None:
        for p in board_doc.get("peripherals") or []:
            if isinstance(p, dict) and p.get("kind") == "uart":
                uart_baud = int(p.get("baud") or 115_200)
                break
    uart_baud = int(uart_baud or 115_200)
    fam = family or _family_from_mpn(mpn)
    uart = ([{"name": "USART1", "baud": uart_baud, "oversampling": 16}]
            if has_uart else [])
    protocols = ([{"name": "log_uart", "kind": "uart",
                   "mode": "dma_tx_irq_rx", "framing": "ascii_line",
                   "commands": ["PING", "LED ON", "LED OFF", "STATUS"]}]
                 if has_uart else [])
    return {
        "schema_version": 1,
        "kind": "firmware-spec",
        "mcu": mpn,
        "target": {"adapter": "stm32" if fam.startswith("stm32") else fam,
                   "family": fam,
                   "hal": "st-hal-vendor" if fam.startswith("stm32") else "esp-idf"},
        "clock_requirements": {
            "sysclk_hz": clock_hz, "policy": "preserve",
            "systick_hz": 1000, "uart": uart,
        },
        "io": io,
        "tasks": [
            {"name": "comm", "period_ms": 10, "wcet_ms": 2.0,
             "priority": 3, "deadline_ms": 10},
            {"name": "ctrl", "period_ms": 100, "wcet_ms": 1.0,
             "priority": 5, "deadline_ms": 100},
        ],
        "state_machine": {
            "name": "main", "initial": "BOOT",
            "states": ["BOOT", "IDLE", "RUN", "FAULT"],
            "transitions": [
                {"from": "BOOT", "event": "init_ok", "to": "IDLE"},
                {"from": "IDLE", "event": "cmd_run", "to": "RUN"},
                {"from": "RUN", "event": "cmd_stop", "to": "IDLE"},
                {"from": "RUN", "event": "fault", "to": "FAULT"},
                {"from": "FAULT", "event": "reset", "to": "BOOT"},
            ],
        },
        "protocols": protocols,
        "test_plan": [
            {"id": "T-RING-001", "kind": "unit", "backend": "host"},
            {"id": "T-FSM-001", "kind": "unit", "backend": "host"},
            {"id": "T-PROTO-001", "kind": "unit", "backend": "host"},
            {"id": "T-IRQ-001", "kind": "integration", "backend": "sim"},
            {"id": "T-LED-001", "kind": "integration", "backend": "sim"},
        ],
        "assumptions": [
            {"id": "F1", "text": "wcet_ms 为预算值，非实测；实板需回填",
             "impact": "仿真/实板结论以测量为准", "needs_user": True},
            {"id": "F2", "text": "业务逻辑为示例骨架，非量产代码",
             "impact": "需人工评审", "needs_user": True},
        ],
        "provenance": {
            "generator": "hwagent fw init",
            "source": "requirements.yaml + board.yaml + silicon.yaml",
            "derived_from": ref,
        },
    }
