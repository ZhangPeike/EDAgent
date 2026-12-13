"""Supported incremental edits for case ②; locked constraints stay untouched."""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .config import Config
from .errors import UnsupportedRequest
from .fsutil import atomic_write_text
from .knowledge import loader
from .netlist import to_protel
from .parts.catalog import Catalog
from .project import Project
from .report.html import render_report
from .safety import apply_files
from .verify.loop import VerifyResult, selection_from_board, verify_project


@dataclass
class ReviseResult:
    project: Project
    verify: VerifyResult
    changes: list[dict] = field(default_factory=list)

    def summary(self) -> dict:
        return {"command": "revise", "project": self.project.status(),
                "verify": self.verify.to_dict(), "changes": self.changes}


def parse_delta(prompt: str) -> set[str]:
    flags: set[str] = set()
    text = prompt.lower()
    if "rgb" in text or "三色" in prompt:
        flags.add("rgb")
    if "按键" in prompt or "停止" in prompt or "启动" in prompt:
        flags.add("button")
    if not flags:
        raise UnsupportedRequest(
            "不支持的增量改版。当前支持：RGB 三色 LED（“RGB/三色”）、"
            "停止/启动按键（“按键/停止/启动”）。板框与层数等锁定约束不能通过修订修改。")
    return flags


def _require_555_board(board: dict) -> None:
    """Incremental edits are defined only for the 555 breathing-lamp topology."""
    u1 = board.get("instances", {}).get("U1")
    nets = board.get("nets", {})
    if u1 is not None:
        mpn = u1.get("mpn", "") or "—"
        value = u1.get("value", "") or "—"
        is_555 = "tlc555" in f"{mpn} {value}".lower()
        detail = f"U1 MPN={mpn}, value={value}"
    else:
        is_555 = False
        detail = "未检测到 U1"
    if is_555 and "LED_K" in nets:
        return
    raise UnsupportedRequest(
        "增量改版目前仅支持 555 呼吸灯项目（U1 为 TLC555 且包含 LED_K 网络）；"
        f"检测到 {detail}，不支持增量修订。")


def _add_rgb(board: dict) -> list[dict]:
    if "D2" in board["instances"]:
        return []
    board["instances"].update({
        "D2": {"kind": "led", "value": "RGB", "lcsc": "C5162234",
               "mpn": "E6C0606RGYC3UDA", "package": "LED-SMD-4P",
               "device_uuid": "8533e4f551bd4b20965778d2eac1e48c"},
        "R10": {"kind": "resistor", "value": "150", "value_ohm": 150,
                "lcsc": "C380887", "mpn": "SYLE0805JN150RP",
                "package": "0805", "device_uuid": "07f6dfec014d41aa983f92b8aee1f2c9"},
        "R11": {"kind": "resistor", "value": "150", "value_ohm": 150,
                "lcsc": "C380887", "mpn": "SYLE0805JN150RP",
                "package": "0805", "device_uuid": "07f6dfec014d41aa983f92b8aee1f2c9"},
        "R12": {"kind": "resistor", "value": "150", "value_ohm": 150,
                "lcsc": "C380887", "mpn": "SYLE0805JN150RP",
                "package": "0805", "device_uuid": "07f6dfec014d41aa983f92b8aee1f2c9"},
    })
    board["nets"]["+5V"].append("D2.2")
    board["nets"]["LED_K"].extend(["R10.1", "R11.1", "R12.1"])
    board["nets"]["RGB_K1"] = ["D2.1", "R10.2"]
    board["nets"]["RGB_K2"] = ["D2.3", "R11.2"]
    board["nets"]["RGB_K3"] = ["D2.4", "R12.2"]
    board.setdefault("peripherals", []).extend([
        {"kind": "led_drive", "led": "D2", "vs": 5.0, "vf": 1.9, "r_ohm": 150},
    ])
    return [{"kind": "add_rgb", "refs": ["D2", "R10", "R11", "R12"]}]


def _add_button(board: dict) -> list[dict]:
    if "SW2" in board["instances"]:
        return []
    board["instances"].update({
        "SW2": {"kind": "switch", "value": "TS-1187A-B-E-B",
                "lcsc": "C2885180", "mpn": "TS-1187A-B-E-B",
                "package": "SW-SMD-4P",
                "device_uuid": "c18fad70bdbe459ba661765fe729dd03"},
        "R13": {"kind": "resistor", "value": "10k", "value_ohm": 10000,
                "lcsc": "C269742", "mpn": "RMC080510K1%N",
                "package": "0805",
                "device_uuid": "f1a2111e4a5342f28f84fd4c297ea099"},
    })
    board["nets"]["+5V"].remove("U1.4")
    board["nets"]["RESET"] = ["U1.4", "R13.2", "SW2.1", "SW2.2"]
    board["nets"]["+5V"].append("R13.1")
    board["nets"]["GND"].extend(["SW2.3", "SW2.4"])
    return [{"kind": "add_button", "refs": ["SW2", "R13"]}]


def revise(project: Project, prompt: str, cfg: Config) -> ReviseResult:
    flags = parse_delta(prompt)
    board = copy.deepcopy(project.read_doc("board"))
    _require_555_board(board)
    catalog = Catalog.load(cfg.parts_catalog)

    changes: list[dict] = []
    if "rgb" in flags:
        changes.extend(_add_rgb(board))
    if "button" in flags:
        changes.extend(_add_button(board))

    ledger = project.read_doc("constraints")
    existing = {c["id"] for c in ledger["constraints"]}
    for ref in sorted({r for c in changes for r in c["refs"]}):
        cid = f"CONST-SEL-{ref}"
        if cid not in existing:
            ledger["constraints"].append({
                "id": cid, "type": "component_selection",
                "value": {"ref": ref, "lcsc": board["instances"][ref]["lcsc"]},
                "locked": False, "source": "derived", "origin": "增量改版新增"})

    selection = selection_from_board(board, catalog)
    netlist = {"refs": {r: {"lcsc": i["lcsc"], "mpn": i["mpn"],
                            "package": i["package"], "value": i["value"]}
                        for r, i in board["instances"].items()},
               "nets": board["nets"],
               "pin_map": {r: {m.split(".", 1)[1]: n
                               for n, ms in board["nets"].items()
                               for m in ms if m.split(".", 1)[0] == r}
                           for r in board["instances"]},
               "nc_pins": board.get("nc_pins", [])}

    def _validate(staging: Path) -> None:
        loader.validate_doc(loader.load_file(staging / "board.yaml"), "board-model")
        loader.validate_doc(loader.load_file(staging / "constraints.yaml"), "ledger")

    apply_files(project.root, {
        "board.yaml": yaml.safe_dump(board, allow_unicode=True, sort_keys=False),
        "constraints.yaml": yaml.safe_dump(ledger, allow_unicode=True, sort_keys=False),
        "netlist.json": json.dumps(netlist, ensure_ascii=False, indent=2),
        "netlist.protel": to_protel(netlist),
    }, "revise", validator=_validate)

    result = verify_project(project, [cfg.rules_dir], catalog, selection=selection)
    project.write_json("verify.json", result.to_dict())
    report = render_report(
        title=f"{project.name} · 修订后",
        verify=result.to_dict(), board=board, ledger=ledger,
        bom=selection.bom(), assumptions=board.get("assumptions", []))
    atomic_write_text(project.path("report"), report)
    return ReviseResult(project=project, verify=result, changes=changes)
