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
from .verify.loop import (CheckResult, VerifyResult, selection_from_board,
                          verify_project)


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


def _part_instance(catalog: Catalog, key: str, kind: str,
                   value: str | None = None, **extra) -> dict:
    part = catalog.get(key)
    inst = {"kind": kind,
            "value": value or part.get("value") or part["mpn"],
            "lcsc": part["lcsc"], "mpn": part["mpn"],
            "package": part["package"]}
    if part.get("device_uuid"):
        inst["device_uuid"] = part["device_uuid"]
    inst.update(extra)
    return inst


def _add_rgb(board: dict, catalog: Catalog) -> list[dict]:
    if "D2" in board["instances"]:
        return []
    board["instances"].update({
        "D2": _part_instance(catalog, "rgb_led_0606", "led", "RGB"),
        "R10": _part_instance(catalog, "res_150r_0805", "resistor", "150",
                              value_ohm=150),
        "R11": _part_instance(catalog, "res_150r_0805", "resistor", "150",
                              value_ohm=150),
        "R12": _part_instance(catalog, "res_150r_0805", "resistor", "150",
                              value_ohm=150),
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


def _add_button(board: dict, catalog: Catalog) -> list[dict]:
    if "SW2" in board["instances"]:
        return []
    board["instances"].update({
        "SW2": _part_instance(catalog, "sw_tact_ts1187", "switch",
                              "TS-1187A-B-E-B"),
        "R13": _part_instance(catalog, "res_10k_0805", "resistor", "10k",
                              value_ohm=10000),
    })
    board["nets"]["+5V"].remove("U1.4")
    board["nets"]["RESET"] = ["U1.4", "R13.2", "SW2.1", "SW2.2"]
    board["nets"]["+5V"].append("R13.1")
    board["nets"]["GND"].extend(["SW2.3", "SW2.4"])
    return [{"kind": "add_button", "refs": ["SW2", "R13"]}]


EXPORT_LABEL = "Gerber/BOM 导出 (嘉立创EDA)"


def _clear_export_label(result: VerifyResult) -> None:
    """A real export clears its unverified label; completeness stays honest."""
    result.unverified = [u for u in result.unverified if u != EXPORT_LABEL]
    result.complete = not result.unverified


def revise(project: Project, prompt: str, cfg: Config, adapter=None,
           use_eda: bool = True, export_artifacts: bool = True) -> ReviseResult:
    flags = parse_delta(prompt)
    board = copy.deepcopy(project.read_doc("board"))
    _require_555_board(board)
    catalog = Catalog.load(cfg.parts_catalog)
    # Capture the pre-change board before any offline mutation so the EDA
    # patch knows exactly which pins changed and which parts are new.
    old_board = copy.deepcopy(board)

    changes: list[dict] = []
    if "rgb" in flags:
        changes.extend(_add_rgb(board, catalog))
    if "button" in flags:
        changes.extend(_add_button(board, catalog))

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

    eda_summary = {"used_eda": False, "uuid": None,
                   "used_editor_fallback": None, "rats": [], "keepouts": 0,
                   "export_files": [], "failure": None, "export_error": None,
                   "degraded": None}
    used_eda = False
    eda_error = None
    export_error = None
    export_files: list[str] = []
    used_fallback = None
    rats: list[str] = []
    keepout_count = 0

    if not use_eda:
        eda_summary["degraded"] = "offline"
    elif not (project.root / "project.eprj3").exists():
        eda_summary["degraded"] = "no_eprj3"
    else:
        from .eda.lceda import LcedaAdapter
        if adapter is None:
            adapter = LcedaAdapter()
        if not getattr(adapter, "available", False):
            eda_summary["degraded"] = "adapter_unavailable"
        else:
            folder = project.root / "project.eprj3"
            eda_file = next(folder.glob("*.eprj3"), None)
            if eda_file is None:
                eda_summary["degraded"] = "no_eprj3"
            else:
                session = None
                try:
                    from .eda.parts import resolve_parts
                    from .eda.project import EdaProject
                    from .eda.revise import patch_eda

                    session = adapter.open(eda_file)
                    used_eda = True
                    eda = EdaProject(folder, eda_file, "", session, {}, {}, {})
                    runtime = resolve_parts(
                        adapter, session,
                        [i["lcsc"] for i in board["instances"].values()])
                    patch = patch_eda(adapter, project.root, eda, old_board,
                                      board, runtime, catalog=catalog)
                    used_fallback = bool(patch.get("used_editor_fallback"))
                    rats = patch.get("rats") or []
                    keepout_count = int(patch.get("keepouts_created") or 0)
                    # Re-run the offline + editor checks against the patched
                    # project: the editor verdicts are the source of truth.
                    result = verify_project(project, [cfg.rules_dir], catalog,
                                            selection=selection,
                                            adapter=adapter, eda_project=eda)
                    result.repairs.append({
                        "kind": "eda_revision",
                        "used_editor_fallback": used_fallback,
                        "keepouts": keepout_count,
                        "rats": rats})
                    if export_artifacts:
                        try:
                            from .eda.export import export_all
                            exported = export_all(adapter, eda, project.root)
                            export_files = [
                                s.get("name")
                                for s in (exported.get("saved") or [])
                                if isinstance(s, dict) and s.get("name")]
                            _clear_export_label(result)
                        except Exception as e:  # noqa: BLE001 - visible failure
                            export_error = str(e)
                            result.passed = False
                            result.checks.append(
                                CheckResult("eda_export", "fail", [export_error]))
                except Exception as e:  # noqa: BLE001 - never fake a pass
                    eda_error = str(e)
                    result.passed = False
                    result.complete = False
                    result.checks.append(
                        CheckResult("eda_revision", "fail", [eda_error]))
                    if "EDA 增量改版失败" not in result.unverified:
                        result.unverified.append("EDA 增量改版失败")
                finally:
                    if session is not None:
                        adapter.close(session)

    eda_summary.update({
        "used_eda": used_eda,
        "used_editor_fallback": used_fallback,
        "keepouts": keepout_count,
        "rats": rats,
        "export_files": export_files,
        "failure": eda_error,
        "export_error": export_error,
    })
    project.write_json("verify.json", result.to_dict())
    project.write_json("eda.json", eda_summary)
    final_selection = result.final_selection or selection
    report = render_report(
        title=f"{project.name} · 修订后",
        verify=result.to_dict(), board=project.read_doc("board"), ledger=ledger,
        bom=final_selection.bom(), assumptions=board.get("assumptions", []))
    atomic_write_text(project.path("report"), report)
    return ReviseResult(project=project, verify=result, changes=changes)
