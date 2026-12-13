"""Board-model + netlist construction and deterministic consistency checks."""
from __future__ import annotations

from dataclasses import dataclass, field

from .circuits.base import CircuitDesign
from .errors import DesignError
from .parts.catalog import Catalog
from .parts.selector import Selection


@dataclass
class BuildResult:
    board_doc: dict
    netlist_doc: dict
    warnings: list[str] = field(default_factory=list)


def build(spec_doc: dict, design: CircuitDesign, selection: Selection,
          catalog: Catalog) -> BuildResult:
    spec = spec_doc["spec"]
    width, height = spec["dimensions"]["max_mm"]
    layers = int(spec["dimensions"].get("layers", 2))

    instances: dict[str, dict] = {}
    for req in design.parts:
        sel = selection.parts[req.ref]
        part = sel.part
        inst = dict(design.instances.get(req.ref, {}))
        inst.update({
            "kind": req.kind,
            "value": req.value or part.get("mpn"),
            "lcsc": part["lcsc"],
            "mpn": part["mpn"],
            "package": part["package"],
            "role": req.role,
        })
        if part.get("device_uuid"):
            inst["device_uuid"] = part["device_uuid"]
        instances[req.ref] = inst

    board_doc = {
        "schema_version": 1,
        "kind": "board-model",
        "board": {
            "name": (spec_doc.get("provenance") or {}).get("name")
                    or spec.get("name") or "board",
            "outline": {"shape": "rect", "width_mm": width, "height_mm": height},
            "layers": layers,
        },
        "supply": design.supply,
        "connectors": [{"ref": p.ref, "type": p.value}
                       for p in design.parts if p.kind == "connector"],
        "instances": instances,
        "nets": design.nets,
        "peripherals": design.peripherals,
        "power_on_sequence": [],
        "assumptions": design.assumptions,
        "nc_pins": design.nc_pins,
        "timer_nets": design.timer_nets,
        "uart_links": design.uart_links,
        "level_pairs": design.level_pairs,
    }

    errors = validate_consistency(board_doc, catalog)
    if errors:
        raise DesignError("板级一致性检查失败: " + " | ".join(errors[:5]))

    netlist_doc = {
        "refs": {r: {"lcsc": i["lcsc"], "mpn": i["mpn"],
                     "package": i["package"], "value": i["value"]}
                 for r, i in instances.items()},
        "nets": design.nets,
        "pin_map": {r: {member.split(".", 1)[1]: net
                        for net, members in design.nets.items()
                        for member in members
                        if member.split(".", 1)[0] == r}
                    for r in instances},
        "nc_pins": design.nc_pins,
    }
    return BuildResult(board_doc=board_doc, netlist_doc=netlist_doc,
                       warnings=list(selection.warnings))


def validate_consistency(board_doc: dict, catalog: Catalog) -> list[str]:
    errors: list[str] = []
    instances = board_doc.get("instances") or {}
    nets = board_doc.get("nets") or {}
    nc = set(board_doc.get("nc_pins") or [])

    seen_pin: dict[str, str] = {}
    for net, members in nets.items():
        if len(members) < 2:
            errors.append(f"net {net}: 少于 2 个引脚")
        for member in members:
            if "." not in member:
                errors.append(f"net {net}: 非法成员 {member!r}")
                continue
            ref, pin = member.split(".", 1)
            if ref not in instances:
                errors.append(f"net {net}: 未知器件 {ref}")
                continue
            inst = instances[ref]
            part_key = _catalog_key_for(inst, catalog)
            if part_key:
                pins = catalog.pin_numbers(part_key)
                if pins and pin not in pins:
                    errors.append(f"{ref}.{pin}: 器件 {part_key} 无此引脚")
            if member in seen_pin and seen_pin[member] != net:
                errors.append(f"{member} 同时出现在 {seen_pin[member]} 与 {net}")
            seen_pin[member] = net

    for member in nc:
        if member in seen_pin:
            errors.append(f"NC 引脚 {member} 仍连接到 {seen_pin[member]}")

    for ref, inst in instances.items():
        lcsc = inst.get("lcsc")
        if not lcsc:
            errors.append(f"{ref}: 缺少 LCSC 料号")
        elif catalog.by_lcsc(lcsc) is None:
            errors.append(f"{ref}: LCSC {lcsc} 不在器件目录中")
        connected = any(m.split(".", 1)[0] == ref
                        for ms in nets.values() for m in ms)
        is_nc = any(m.split(".", 1)[0] == ref for m in nc)
        if inst.get("kind") == "ic" and not connected and not is_nc:
            errors.append(f"{ref}: IC 无任何连接")
    return errors


def _catalog_key_for(inst: dict, catalog: Catalog) -> str | None:
    lcsc = inst.get("lcsc")
    if lcsc:
        for key, part in catalog.entries.items():
            if part["lcsc"] == lcsc:
                return key
    mpn = inst.get("mpn")
    if mpn:
        for key, part in catalog.entries.items():
            if part.get("mpn") == mpn:
                return key
    return None


def to_protel(netlist_doc: dict) -> str:
    lines = ["(Protel netlist generated by hwagent)", ""]
    for net in sorted(netlist_doc.get("nets", {})):
        members = " ".join(
            f"{m.split('.', 1)[0]} {m.split('.', 1)[1]}"
            for m in netlist_doc["nets"][net])
        lines.append(f"({net} {members})")
    return "\n".join(lines) + "\n"
