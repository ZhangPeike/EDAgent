"""Build and validate silicon.yaml from the board model + MCU facts + spec.

The board model is the sole fact source. Every pin/net mismatch, clock
over-range, DMA/IRQ conflict is reported — never silently dropped.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from ..errors import DesignError, SchemaError
from .targets import get_target
from .targets.base import TargetError

MCU_ROOT = Path(__file__).resolve().parents[2] / "hardware-knowledge/components/mcu"


def _target(facts: dict):
    return get_target(facts.get("target") or "stm32")


def load_mcu_facts(mpn: str, root: Path = MCU_ROOT) -> dict:
    path = Path(root) / f"{mpn.lower()}.yaml"
    if not path.exists():
        raise DesignError(f"缺少 MCU 知识工件: {path}")
    from ..knowledge import loader
    doc = loader.load_file(path)
    loader.validate_doc(doc, "knowledge")
    return doc


def find_mcu_ref(board_doc: dict, mpn: str | None = None) -> str:
    from .spec import find_mcu
    ref, inst = find_mcu(board_doc)
    if mpn and str(inst.get("mpn") or "").upper() != mpn.upper():
        raise DesignError(
            f"板上 MCU {inst.get('mpn')} 与请求的 {mpn} 不一致")
    return ref


def solve_clock(facts: dict, target_hz: int = 72_000_000) -> dict:
    try:
        return _target(facts).solve_clock(facts, target_hz).to_dict()
    except TargetError as e:
        raise DesignError(str(e)) from e


def build_silicon(*, board_doc: dict, netlist_doc: dict, mcu_mpn: str,
                  facts: dict, firmware_spec: dict) -> dict:
    ref = find_mcu_ref(board_doc, mcu_mpn)
    inst = board_doc["instances"][ref]
    signals = inst.get("signals") or {}
    if not signals:
        raise DesignError(f"{ref} 缺少引脚复用表 (signals)，无法生成 silicon.yaml")

    target_hz = int((firmware_spec.get("clock_requirements") or {})
                    .get("sysclk_hz", 72_000_000))
    clock = solve_clock(facts, target_hz)

    pin_map = (netlist_doc.get("pin_map") or {}).get(ref) or {}
    nc = {str(x).split(".", 1)[1] for x in (board_doc.get("nc_pins") or [])
          if str(x).startswith(ref + ".")}

    pins: list[dict] = []
    errors: list[str] = []
    for pin_no, sig in sorted(signals.items(), key=lambda kv: str(kv[0])):
        sig = dict(sig)
        signal = sig.get("signal") or ""
        fn = _target(facts).pin_function(facts, pin_no, signal,
                                       str(sig.get("mode") or ""))
        if fn is None:
            errors.append(f"{ref}.{pin_no}: {facts['part']} 无此引脚/复用功能 {signal!r}")
            continue
        net = sig.get("net") or ""
        board_net = pin_map.get(str(pin_no))
        if board_net != net:
            errors.append(
                f"{ref}.{pin_no}: 板级网络 {board_net!r} 与引脚复用表 {net!r} 不一致")
        pins.append({
            "mcu_pin": fn["port"], "pin_no": pin_no, "signal": signal,
            "mode": sig.get("mode") or "GPIO",
            **({"alternate": sig["alternate"]} if sig.get("alternate") else {}),
            **({"init": sig["init"]} if sig.get("init") else {}),
            "net": net,
        })
    if errors:
        raise DesignError("引脚交叉核对失败: " + " | ".join(errors[:5]))

    used = {str(p["pin_no"]) for p in pins}
    all_pins = {str(k) for k in (facts.get("pins") or {})}
    unused = sorted(all_pins - used, key=lambda x: int(x) if x.isdigit() else 0)
    missing_nc = [p for p in unused if p not in nc]
    if missing_nc:
        raise DesignError(
            f"{ref} 有 {len(missing_nc)} 个未使用引脚未列入 nc_pins: {missing_nc[:8]}")

    assumptions = list(firmware_spec.get("assumptions") or [])
    # DMA + IRQ for the requested UARTs (STM32 only; ESP-IDF owns UART/DMA).
    dma: list[dict] = []
    irq: list[dict] = []
    is_stm32 = str(facts.get("family") or "").startswith("stm32")
    for uart in (() if not is_stm32 else (firmware_spec.get("clock_requirements") or {}).get("uart") or []):
        name = uart.get("name") or "USART1"
        tx = _target(facts).dma_for(facts, f"{name}_TX")
        if tx is None:
            if not (facts.get("dma") or {}).get("requests"):
                # Target facts have no DMA map (e.g. STM32H753 subset): skip
                # DMA and record it as an assumption rather than inventing one.
                if not any(a.get("id") == "A-DMA" for a in assumptions):
                    assumptions.append({
                        "id": "A-DMA",
                        "text": f"{facts.get('part')} 知识库未提供 DMA 请求映射，silicon 不生成 DMA 配置",
                        "impact": "需按芯片参考手册人工补全 DMA 分配", "needs_user": True})
                continue
            raise DesignError(f"知识库未给出 {name}_TX 的 DMA 请求映射")
        stream = tx.get("stream") or ""
        tx["irq"] = (stream + "_IRQn") if stream.startswith("DMA1_Channel") else f"{name}_IRQn"
        dma.append(tx)
        for irq_name, preempt in ((f"{name}_IRQn", 3),
                                  (tx.get("irq"), 2)):
            if not irq_name:
                continue
            vector = _target(facts).irq_vector(facts, irq_name)
            if vector is None:
                raise DesignError(f"知识库未给出 {irq_name} 的向量号")
            irq.append({"name": irq_name, "vector": vector,
                        "preempt": preempt, "sub": 0})
    if is_stm32:
        irq.append({"name": "SysTick", "preempt": 15, "sub": 0})

    tasks = (firmware_spec.get("tasks") or [])
    sim = _target(facts).memory_regions(facts, "sim")
    sim_profile = {"qemu": {
        "machine": "stm32vldiscovery" if facts.get("family") == "stm32f1" else None,
        "cpu": facts.get("core"),
        "ram_kb": sim.get("ram_kb"), "flash_kb": sim.get("flash_kb"),
        "dma": "disabled", "console": "semihosting",
        "available": bool(sim.get("available", True)),
        "limitations": [
            "QEMU 机器为 STM32F100（F1 子族），不是 F103C8T6 实芯片",
            "DMA1 未被 QEMU stm32vldiscovery 建模，仿真不覆盖 DMA 通路",
            "仅用于逻辑/状态机/协议回归，不代表实板实时性",
        ] if facts.get("family") == "stm32f1" else [
            f"无 {facts.get('part')} 的 QEMU 机器模型",
        ]}}
    if not sim.get("available", True):
        sim_profile["qemu"]["reason"] = sim.get("reason")

    if facts.get("family") == "stm32h7":
        assumptions.append({
            "id": "A-H7PLL",
            "text": "STM32H753 PLL 参数未按 RM0433 逐项求解，SYSCLK 目标值需人工核对",
            "impact": "时钟树数值可能需按 H7 参考手册调整", "needs_user": True})
    if facts.get("family") == "stm32g4":
        assumptions.append({
            "id": f"A{len(assumptions)+1}",
            "text": "G4 等待周期使用保守 FLASH_LATENCY_2，需按 RM0440 复核",
            "impact": "仅影响 Flash 访问等待，不影响编译；实板需复核",
            "needs_user": True})

    return {
        "schema_version": 1,
        "kind": "silicon",
        "mcu": {"part": facts["part"], "family": facts["family"],
                "adapter": facts.get("target") or "stm32", "package": facts["package"],
                "core": facts["core"], "flash_kb": facts.get("flash_kb"),
                "ram_kb": facts.get("ram_kb")},
        "clock_tree": clock,
        "pins": pins,
        "unused_pins": unused,
        "dma": dma,
        "irq": irq,
        "rtos": {"kernel": "freertos" if facts.get("target") == "esp32" else "baremetal",
                 "scheduler": "periodic", "tasks": tasks},
        "power_on_sequence": [],
        "sim_profiles": sim_profile,
        "assumptions": assumptions,
        "provenance": {
            "generator": "hwagent fw init",
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "sources": ["board.yaml", "netlist.json",
                        f"hardware-knowledge/components/mcu/{mcu_mpn.lower()}.yaml",
                        "firmware-spec.json"],
            "evidence": "datasheet-backed",
        },
    }


def validate_silicon(doc: dict, facts: dict | None = None) -> list[str]:
    from ..knowledge import loader
    try:
        loader.validate_doc(doc, "silicon")
    except SchemaError as e:
        return [str(e)]
    errors: list[str] = []
    seen: dict[str, str] = {}
    for p in doc.get("pins") or []:
        key = str(p.get("pin_no"))
        if key in seen:
            errors.append(f"引脚 {key} 重复分配")
        seen[key] = p.get("signal")
        if facts is not None:
            fn = _target(facts).pin_function(facts, key, p.get("signal") or "",
                                      str(p.get("mode") or ""))
            if fn is None:
                errors.append(f"引脚 {key} 无复用功能 {p.get('signal')!r}")
    return errors


def check_pin_cross(board_doc: dict, netlist_doc: dict, silicon: dict,
                    facts: dict) -> list[str]:
    errors: list[str] = []
    ref = None
    for r, inst in (board_doc.get("instances") or {}).items():
        if isinstance(inst, dict) and (inst.get("kind") == "mcu"
                                       or str(inst.get("mpn", "")).upper().startswith(("STM32", "ESP32"))):
            ref = r
            break
    if ref is None:
        return ["板上没有 MCU"]
    pin_map = (netlist_doc.get("pin_map") or {}).get(ref) or {}
    for p in silicon.get("pins") or []:
        pin_no = str(p.get("pin_no"))
        if pin_map.get(pin_no) != p.get("net"):
            errors.append(
                f"{ref}.{pin_no}: silicon 网络 {p.get('net')!r} != 网表 {pin_map.get(pin_no)!r}")
    return errors


def check_dma_irq(silicon: dict, facts: dict) -> list[str]:
    errors: list[str] = []
    channels: dict[str, str] = {}
    for d in silicon.get("dma") or []:
        stream = d.get("stream")
        if stream in channels:
            errors.append(f"DMA 流 {stream} 被 {channels[stream]} 与 {d.get('peripheral')} 同时占用")
        channels[stream] = d.get("peripheral")
        if facts.get("dma", {}).get("dmamux"):
            errors.append(
                f"{d.get('peripheral')}: G4 使用 DMAMUX，请求映射未验证，需人工核对")
    vectors: dict[str, str] = {}
    for i in silicon.get("irq") or []:
        name = i.get("name")
        if name in vectors:
            errors.append(f"IRQ {name} 重复分配")
        vectors[name] = name
        vector = i.get("vector")
        if vector is not None and _target(facts).irq_vector(facts, name) is None:
            errors.append(f"IRQ {name} 不在知识库向量表中")
    return errors
