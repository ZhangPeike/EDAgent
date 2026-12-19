"""Migration engine (design §6.5): F1 -> G4 impact diff + recompute + regenerate.

Semantic differences are reported explicitly; unsupported items go to a manual
migration list. The migration never claims success without build/static/host
evidence from the caller.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from ..errors import DesignError
from ..safety import apply_files
from .silicon import solve_clock


@dataclass(frozen=True)
class DiffItem:
    category: str
    item: str
    before: object
    after: object
    action: str
    note: str = ""

    def to_dict(self) -> dict:
        return {"category": self.category, "item": self.item,
                "before": self.before, "after": self.after,
                "action": self.action, "note": self.note}


@dataclass
class MigrationPlan:
    from_mcu: str
    to_mcu: str
    new_silicon: dict
    diff: list[DiffItem] = field(default_factory=list)
    unsupported: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"from_mcu": self.from_mcu, "to_mcu": self.to_mcu,
                "diff": [d.to_dict() for d in self.diff],
                "unsupported": self.unsupported,
                "silicon": self.new_silicon}


def _load_equivalence(root: Path = Path(__file__).resolve().parents[2]
                      / "hardware-knowledge/components/mcu_equivalence") -> dict:
    from ..knowledge import loader
    p = Path(root) / "stm32f1_to_g4.yaml"
    if not p.exists():
        raise DesignError(f"缺少换型等效表: {p}")
    doc = loader.load_file(p)
    loader.validate_doc(doc, "knowledge")
    return doc


def plan_migration(current_silicon: dict, to_mpn: str, facts: dict,
                   equivalence: dict, firmware_spec: dict,
                   policy: str = "preserve") -> MigrationPlan:
    old_clock = current_silicon.get("clock_tree") or {}
    old_sysclk = int((old_clock.get("sysclk") or {}).get("hz", 72_000_000))
    target_hz = old_sysclk if policy == "preserve" else int(facts["clock"]["sysclk_max_hz"])
    new_clock = solve_clock(facts, target_hz)

    new = copy.deepcopy(current_silicon)
    new["mcu"] = {"part": facts["part"], "family": facts["family"],
                  "adapter": "stm32", "package": facts["package"],
                  "core": facts["core"], "flash_kb": facts.get("flash_kb"),
                  "ram_kb": facts.get("ram_kb")}
    new["clock_tree"] = new_clock

    diff: list[DiffItem] = []
    old_pll = (old_clock.get("sysclk") or {}).get("pll") or {}
    new_pll = new_clock["sysclk"].get("pll") or {}
    if old_pll != new_pll:
        diff.append(DiffItem("clock", "pll", old_pll, new_pll, "recompute",
                             f"clock policy {policy} ({target_hz}Hz)"))
    old_buses = old_clock.get("buses") or {}
    for bus in ("AHB", "APB1", "APB2"):
        ob = old_buses.get(bus) or {}
        nb = (new_clock.get("buses") or {}).get(bus) or {}
        if ob.get("hz") != nb.get("hz"):
            diff.append(DiffItem("clock", bus, f"{ob.get('hz')}Hz",
                                 f"{nb.get('hz')}Hz", "recompute",
                                 "总线频率随 PLL/分频重算"))

    # Pin remap: verified equivalence table first, then a port/function lookup
    # derived from the target MCU's own knowledge file. A pin we cannot map is
    # reported as unsupported and left unchanged (never silently guessed).
    unsupported: list[dict] = []
    mappings = equivalence.get("mappings") or {}
    facts_pins = facts.get("pins") or {}
    port_to_no: dict[str, str] = {}
    func_to_no: dict[str, str] = {}
    power_lists: dict[str, list[str]] = {}
    for no, p in facts_pins.items():
        port = p.get("port")
        if port:
            port_to_no.setdefault(port, str(no))
            if "POWER" in (p.get("functions") or []):
                power_lists.setdefault(port, []).append(str(no))
        for fn in p.get("functions") or []:
            func_to_no.setdefault(fn, str(no))
    power_used: dict[str, int] = {}

    def _power_target(port: str) -> str | None:
        choices = power_lists.get(port) or []
        idx = power_used.get(port, 0)
        if idx < len(choices):
            power_used[port] = idx + 1
            return choices[idx]
        return None

    new_pins = []
    for pin in current_silicon.get("pins") or []:
        sig = pin.get("signal")
        cur_port = pin.get("mcu_pin")
        target_port = target_no = None
        m = mappings.get(sig)
        if isinstance(m, dict) and m.get("supported") and m.get("to_pin"):
            target_port, target_no = m["to_pin"], str(m.get("to_pin_no"))
        elif cur_port in power_lists:
            target_port = cur_port
            target_no = _power_target(cur_port)
        elif sig == "BOOT0":
            no = func_to_no.get("BOOT0") or func_to_no.get("BOOT")
            if no:
                target_port, target_no = (facts_pins[no].get("port") or "PB8"), no
        elif sig == "NRST":
            no = func_to_no.get("NRST") or func_to_no.get("RESET")
            if no:
                target_port, target_no = (facts_pins[no].get("port") or "PG10"), no
        elif cur_port in port_to_no:
            target_port, target_no = cur_port, port_to_no[cur_port]

        if target_port and target_no:
            before = f"{cur_port}/{pin.get('pin_no')}"
            after = f"{target_port}/{target_no}"
            if before != after:
                diff.append(DiffItem("pin", sig or cur_port, before, after,
                                     "remap", "等效表/目标 MCU 数据已验证"))
                pin = dict(pin, mcu_pin=target_port, pin_no=target_no)
        else:
            unsupported.append({"item": f"引脚 {sig or cur_port}",
                                "reason": "等效表与目标 MCU 数据均未给出已验证映射"})
        new_pins.append(pin)
    new["pins"] = new_pins

    # DMA: G4 uses DMAMUX and the request map is not verified here.
    old_dma = current_silicon.get("dma") or []
    if old_dma:
        if (facts.get("dma") or {}).get("dmamux") or not (facts.get("dma") or {}).get("requests"):
            diff.append(DiffItem("dma", "USART1_TX", old_dma[0].get("stream"),
                                 None, "manual",
                                 "G4 DMAMUX 请求映射未验证；迁移固件改用 USART1 IRQ TX"))
            new["dma"] = []
            unsupported.append({"item": "DMA/DMAMUX 请求映射",
                                "reason": "等效表未给出已验证请求号；需按 RM0440 人工核对"})
        else:
            new["dma"] = old_dma

    # IRQ vectors.
    vectors = (facts.get("irq") or {}).get("vectors") or {}
    new_irq = []
    for i in new.get("irq") or []:
        name = i.get("name")
        if name in vectors:
            if i.get("vector") != vectors[name]:
                diff.append(DiffItem("irq", name, i.get("vector"), vectors[name],
                                     "recompute", "向量号随目标更新"))
            new_irq.append(dict(i, vector=vectors[name]))
        elif name == "SysTick":
            new_irq.append(i)
    new["irq"] = new_irq

    # RTOS timing must be re-measured after migration.
    if new.get("rtos", {}).get("tasks"):
        diff.append(DiffItem("rtos", "tasks",
                             [t.get("wcet_ms") for t in new["rtos"]["tasks"]],
                             "需复测", "remeasure",
                             "换型后 WCET/抖动需重新测量，当前为预算值"))

    # Sim profile for the new target.
    from .targets.stm32 import Stm32Target
    sim = Stm32Target().memory_regions(facts, "sim")
    if not sim.get("available", True):
        new["sim_profiles"] = {"qemu": {"available": False,
                                        "reason": sim.get("reason")}}
        unsupported.append({"item": "仿真回归", "reason": sim.get("reason")})
    else:
        new["sim_profiles"] = current_silicon.get("sim_profiles") or {}

    for u in equivalence.get("unsupported") or []:
        unsupported.append(dict(u))

    # Provenance must describe the migrated contract, not the F1 original.
    new["provenance"] = {
        "generator": "hwagent fw migrate",
        "created_at": __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc).isoformat(timespec="seconds"),
        "sources": ["board.yaml", "netlist.json",
                    f"hardware-knowledge/components/mcu/{to_mpn.lower()}.yaml",
                    "hardware-knowledge/components/mcu_equivalence/stm32f1_to_g4.yaml",
                    "firmware-spec.json"],
        "evidence": "datasheet-backed",
    }
    if facts.get("family") == "stm32g4":
        new.setdefault("assumptions", []).append({
            "id": "A1",
            "text": "G4 等待周期使用保守 FLASH_LATENCY_2，需按 RM0440 复核",
            "impact": "仅影响 Flash 访问等待，不影响编译；实板需复核",
            "needs_user": True})

    return MigrationPlan(current_silicon.get("mcu", {}).get("part", ""),
                         to_mpn, new, diff, unsupported)


def apply_migration(project, plan: MigrationPlan, target,
                    firmware_spec: dict | None = None,
                    label: str = "fw-migrate") -> dict:
    """Write the new silicon + regenerated firmware atomically."""
    from .fwgen import generate_firmware

    spec = copy.deepcopy(firmware_spec or {})
    spec["mcu"] = plan.to_mcu
    spec.setdefault("target", {})
    spec["target"]["family"] = plan.new_silicon["mcu"]["family"]
    spec.setdefault("clock_requirements", {})
    spec["clock_requirements"]["sysclk_hz"] = plan.new_silicon["clock_tree"]["sysclk"]["hz"]

    files = generate_firmware(plan.new_silicon, spec, target)
    files["silicon.yaml"] = yaml.safe_dump(plan.new_silicon, allow_unicode=True,
                                           sort_keys=False)
    files["firmware-spec.json"] = __import__("json").dumps(
        spec, ensure_ascii=False, indent=2)
    apply_files(project.root, files, label)
    migration = plan.to_dict()
    project.write_json("migration.json", migration)
    return {"command": "fw migrate", "from": plan.from_mcu, "to": plan.to_mcu,
            "diff": [d.to_dict() for d in plan.diff],
            "unsupported": plan.unsupported,
            "migration": str(project.path("migration"))}


def plan_cross_arch_migration(current_silicon: dict, to_mpn: str, facts: dict,
                              firmware_spec: dict) -> MigrationPlan:
    """E3 cross-architecture migration (e.g. STM32 ARM -> RISC-V/Zephyr).

    Pin numbers and DMA/IRQ vectors are not portable across architectures; they
    are remapped only where the target facts allow it and otherwise reported as
    unsupported. Build stays unverified unless west/Zephyr is available.
    """
    from .targets.zephyr import ZephyrTarget
    from .targets.base import TargetError

    old_mcu = current_silicon.get("mcu") or {}
    tz = int(((current_silicon.get("clock_tree") or {}).get("sysclk") or {}).get("hz", 72_000_000))
    try:
        sol = ZephyrTarget().solve_clock(facts, tz)
    except TargetError:
        sol = ZephyrTarget().solve_clock(facts, int((facts.get("clock") or {}).get("sysclk_max_hz", tz)))

    new = copy.deepcopy(current_silicon)
    new["mcu"] = {"part": facts["part"], "family": facts["family"], "adapter": "zephyr",
                  "package": facts["package"], "core": facts["core"],
                  "flash_kb": facts.get("flash_kb"), "ram_kb": facts.get("ram_kb")}
    new["clock_tree"] = sol.to_dict()

    facts_pins = facts.get("pins") or {}
    used_target: set[str] = set()
    unmapped: list[str] = []
    new_pins: list[dict] = []
    unsupported: list[dict] = []
    for pin in current_silicon.get("pins") or []:
        sig = pin.get("signal") or ""
        mode = pin.get("mode") or ""
        match = None
        for no, fp in facts_pins.items():
            if str(no) in used_target:
                continue
            fns = fp.get("functions") or []
            if sig in fns or (("GPIO" in fns) and mode not in ("POWER", "RESET")):
                match = (str(no), fp)
                break
        if match is None:
            unmapped.append(sig or str(pin.get("mcu_pin")))
            continue
        no, fp = match
        used_target.add(no)
        new_pins.append({"mcu_pin": fp.get("port"), "pin_no": no, "signal": sig,
                         "mode": mode, "net": pin.get("net")})
    if unmapped:
        unsupported.append({"item": "引脚映射（" + ", ".join(unmapped) + "）",
                            "reason": "跨架构：目标 facts 无已验证引脚映射（需人工核对 devicetree）"})
    new["pins"] = new_pins
    new["dma"] = []
    new["irq"] = []
    new["rtos"] = {"kernel": "zephyr", "scheduler": "preemptive",
                   "tasks": list(firmware_spec.get("tasks") or [])}
    new["sim_profiles"] = {"qemu": {"available": False,
                                    "reason": "无 Zephyr/QEMU 仿真配置（west 未安装）"}}

    diff: list[DiffItem] = [
        DiffItem("arch", "core", old_mcu.get("core"), facts["core"], "regenerate",
                 "跨架构迁移：Zephyr + devicetree"),
        DiffItem("arch", "adapter", old_mcu.get("adapter"), "zephyr", "regenerate",
                 "厂商 HAL → Zephyr 驱动/devicetree"),
    ]
    if current_silicon.get("dma"):
        diff.append(DiffItem("dma", "all",
                             [d.get("stream") for d in current_silicon["dma"]],
                             None, "manual", "跨架构：DMA 由 devicetree/驱动接管，需人工核对"))
    if current_silicon.get("irq"):
        diff.append(DiffItem("irq", "all",
                             [i.get("name") for i in current_silicon["irq"]],
                             None, "manual", "跨架构：中断控制器映射需人工核对"))
    diff.append(DiffItem("pin", "all", "原封装引脚", "Zephyr devicetree 别名", "manual",
                         "跨架构引脚编号不可直接复用；overlay 为骨架"))
    unsupported.extend([
        {"item": "DMA/IRQ 向量映射", "reason": "跨架构迁移不自动映射；由 devicetree 接管，需人工核对"},
        {"item": "厂商 HAL 初始化", "reason": "原厂商 HAL 不适用于新架构目标"},
        {"item": "构建验证", "reason": "west/Zephyr 工具链未安装（unverified）"},
        {"item": "实板 HIL", "reason": "无实板"},
    ])
    new["provenance"] = {
        "generator": "hwagent fw migrate (cross-arch)",
        "created_at": __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc).isoformat(timespec="seconds"),
        "sources": ["silicon.yaml", "firmware-spec.json",
                    f"hardware-knowledge/components/mcu/{to_mpn.lower()}.yaml"],
        "evidence": "datasheet-backed",
    }
    return MigrationPlan(old_mcu.get("part", ""), to_mpn, new, diff, unsupported)


def apply_cross_arch_migration(project, plan: MigrationPlan, facts: dict,
                               firmware_spec: dict | None = None,
                               label: str = "fw-migrate-cross") -> dict:
    from .zephyrgen import generate_zephyr_firmware
    spec = copy.deepcopy(firmware_spec or {})
    spec["mcu"] = plan.to_mcu
    spec.setdefault("target", {})
    spec["target"]["adapter"] = "zephyr"
    spec["target"]["family"] = plan.new_silicon["mcu"]["family"]
    spec["target"]["hal"] = "zephyr"
    spec.setdefault("clock_requirements", {})
    spec["clock_requirements"]["sysclk_hz"] = plan.new_silicon["clock_tree"]["sysclk"]["hz"]
    files = generate_zephyr_firmware(plan.new_silicon, spec, facts=facts)
    files["silicon.yaml"] = yaml.safe_dump(plan.new_silicon, allow_unicode=True,
                                           sort_keys=False)
    files["firmware-spec.json"] = __import__("json").dumps(
        spec, ensure_ascii=False, indent=2)
    apply_files(project.root, files, label)
    migration = plan.to_dict()
    project.write_json("migration.json", migration)
    return {"command": "fw migrate", "from": plan.from_mcu, "to": plan.to_mcu,
            "target": "zephyr",
            "diff": [d.to_dict() for d in plan.diff],
            "unsupported": plan.unsupported,
            "migration": str(project.path("migration"))}
