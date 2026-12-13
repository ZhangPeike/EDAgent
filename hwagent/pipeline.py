"""`hwagent new` orchestration: offline deterministic core + live EDA build."""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import yaml

from .circuits import build as build_circuit
from .config import Config
from .fsutil import atomic_write_text
from .knowledge import loader
from .ledger import build_ledger
from .netlist import build as build_netlist
from .parts.catalog import Catalog
from .parts.selector import Selection, select
from .planner.plan import plan
from .project import Project
from .report.html import render_report
from .safety import apply_files
from .verify.loop import CheckResult, VerifyResult, verify_project


@dataclass
class NewResult:
    project: Project
    verify: VerifyResult
    selection: Selection
    report_path: Path
    eda: dict | None = None

    def summary(self) -> dict:
        return {"command": "new",
                "project": self.project.status(),
                "verify": self.verify.to_dict(),
                "report": str(self.report_path),
                "eda": self.eda}


def _name_from_path(out: Path) -> str:
    return out.name or "board"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _live_parts_cache(runtime: dict, selection: Selection) -> dict:
    """Live-resolved library data, enriched with catalog price/package fields."""
    by_lcsc = {s.part["lcsc"]: s.part for s in selection.parts.values()}
    parts: dict[str, dict] = {}
    for lcsc, rp in runtime.items():
        catalog_part = by_lcsc.get(lcsc, {})
        parts[lcsc] = {
            "mpn": rp.mpn,
            "package": catalog_part.get("package"),
            "price_cny": catalog_part.get("price_cny"),
            "price_source": catalog_part.get("price_source"),
            "source": catalog_part.get("source"),
            "symbol_name": rp.symbol_name,
            "footprint_name": rp.footprint_name,
            "library_uuid": rp.library_uuid,
            "symbol_uuid": rp.symbol_uuid,
            "footprint_uuid": rp.footprint_uuid,
            "device_uuid": rp.device_uuid,
            "align_x": rp.align_x,
            "align_y": rp.align_y,
        }
    return {"fetched_at": _utc_now(), "live_checked": True,
            "note": "在线库解析（嘉立创EDA）", "parts": parts}


def create(prompt: str, out_dir: str | Path, cfg: Config,
           adapter=None, use_eda: bool = True,
           export_artifacts: bool = True) -> NewResult:
    out = Path(out_dir)
    project = Project.create(out, _name_from_path(out), prompt)
    catalog = Catalog.load(cfg.parts_catalog)
    rules = loader.load_rules([cfg.rules_dir])

    outcome = plan(prompt, cfg,
                   catalog_lcsc={p["lcsc"] for p in catalog.entries.values()},
                   rules=rules)
    project.write_json("proposals/planner.json",
                       {"source": outcome.source, "audit": outcome.audit,
                        "doc": outcome.doc})
    design = build_circuit(outcome.doc["design"]["circuit"], outcome.doc)
    selection = select(design.parts, catalog)
    built = build_netlist(outcome.doc, design, selection, catalog)
    built.board_doc["board"]["name"] = project.name
    ledger = build_ledger(outcome.doc, built.board_doc)
    loader.validate_doc(outcome.doc, "spec")
    loader.validate_doc(built.board_doc, "board-model")
    loader.validate_doc(ledger, "ledger")

    parts_cache = {
        "fetched_at": None,
        "live_checked": False,
        "note": "未连接嘉立创EDA会话；以下为目录快照，价格来源逐项标注",
        "parts": {s.part["lcsc"]: {
            "mpn": s.part["mpn"], "package": s.part["package"],
            "price_cny": s.part["price_cny"],
            "price_source": s.part["price_source"],
            "source": s.part.get("source")}
            for s in selection.parts.values()},
    }
    files = {
        "requirements.yaml": yaml.safe_dump(outcome.doc, allow_unicode=True,
                                            sort_keys=False),
        "board.yaml": yaml.safe_dump(built.board_doc, allow_unicode=True,
                                     sort_keys=False),
        "constraints.yaml": yaml.safe_dump(ledger, allow_unicode=True,
                                           sort_keys=False),
        "netlist.json": json.dumps(built.netlist_doc, ensure_ascii=False, indent=2),
        "parts_cache.json": json.dumps(parts_cache, ensure_ascii=False, indent=2),
    }

    def _validate(staging: Path) -> None:
        for rel, kind in (("requirements.yaml", "spec"),
                          ("board.yaml", "board-model"),
                          ("constraints.yaml", "ledger")):
            loader.validate_doc(loader.load_file(staging / rel), kind)

    apply_files(project.root, files, "initial", validator=_validate)

    eda = None
    eda_uuid = None
    routed: dict = {}
    export_files: list[str] = []
    eda_error = None
    export_error = None
    degraded = None

    if use_eda:
        from .eda.lceda import LcedaAdapter
        if adapter is None:
            adapter = LcedaAdapter()
        if getattr(adapter, "available", False):
            try:
                from .eda.parts import resolve_parts
                from .eda.project import scaffold
                from .pcbgen.placer import place
                from .pcbgen.writer import route_and_emit, write_pcb
                from .schgen.writer import write_schematic

                eda = scaffold(adapter, project.root, project.name)
                eda_uuid = eda.uuid
                runtime = resolve_parts(
                    adapter, eda.session,
                    [s.part["lcsc"] for s in selection.parts.values()])
                # Live resolution succeeded: refresh the cache immediately so
                # debugging data survives a later PCB/route failure.
                project.write_json("parts_cache.json",
                                   _live_parts_cache(runtime, selection))
                write_schematic(adapter, eda, built.board_doc, runtime)
                placements = place(built.board_doc, catalog)
                placed = write_pcb(adapter, eda, built.board_doc, placements,
                                   runtime)
                routed = route_and_emit(adapter, eda, built.board_doc,
                                        placed["pads"], built.netlist_doc)
            except Exception as e:  # noqa: BLE001 - report, never fake a pass
                eda_error = str(e)
                if eda is not None:
                    try:
                        eda.close(adapter)
                    except Exception:  # noqa: BLE001 - close is best effort
                        pass
                eda = None
        else:
            degraded = "adapter_unavailable"
    else:
        degraded = "offline"

    try:
        result = verify_project(project, [cfg.rules_dir], catalog,
                                selection=selection,
                                adapter=adapter if eda is not None else None,
                                eda_project=eda)
    except Exception as e:  # noqa: BLE001 - live checks raised, degrade honestly
        if eda is None:
            raise
        try:
            eda.close(adapter)
        except Exception:  # noqa: BLE001
            pass
        eda = None
        eda_error = eda_error or f"EDA 检查失败: {e}"
        # Fall back to the offline verdict; the eda_build failure below is
        # what makes the run fail visibly.
        result = verify_project(project, [cfg.rules_dir], catalog,
                                selection=selection)

    if eda_error is not None:
        result.passed = False
        result.complete = False
        result.checks.append(CheckResult("eda_build", "fail", [eda_error]))
        result.unverified.append("EDA 工程构建失败")
    if export_artifacts and eda is not None:
        try:
            from .eda.export import export_all
            exported = export_all(adapter, eda, project.root)
            export_files = [s.get("name") for s in (exported.get("saved") or [])
                            if isinstance(s, dict) and s.get("name")]
            # A real export clears its stale unverified label. Completeness
            # stays honest (DFM / known netlist error may keep it false).
            result.unverified = [u for u in result.unverified
                                 if u != "Gerber/BOM 导出 (嘉立创EDA)"]
            result.complete = not result.unverified
        except Exception as e:  # noqa: BLE001 - visible export failure
            export_error = str(e)
            result.passed = False
            result.checks.append(CheckResult("eda_export", "fail",
                                             [export_error]))
    if eda is not None:
        eda.close(adapter)

    project.write_json("verify.json", result.to_dict())
    eda_summary = {
        "used_eda": eda is not None,
        "uuid": eda_uuid,
        "used_editor_fallback": (routed.get("used_editor_fallback")
                                 if routed else None),
        "own_tracks": routed.get("own_tracks") if routed else None,
        "own_vias": routed.get("own_vias") if routed else None,
        "tracks": routed.get("tracks") if routed else None,
        "vias": routed.get("vias") if routed else None,
        "unrouted": routed.get("unrouted", []) if routed else [],
        "export_files": export_files,
        "failure": eda_error,
        "export_error": export_error,
        "degraded": degraded,
    }
    project.write_json("eda.json", eda_summary)

    # Repairs may have rewritten board.yaml and swapped parts: report the
    # on-disk board and the final selection rather than pre-repair state.
    report_board = project.read_doc("board")
    final_selection = result.final_selection or selection
    report = render_report(
        title=f"{project.root.name} · hwagent",
        verify=result.to_dict(),
        board=report_board,
        ledger=ledger,
        bom=final_selection.bom(),
        assumptions=report_board.get("assumptions", []),
        rule_stats={"loaded": len(rules),
                    "executable": len(loader.executable_rules(rules))},
    )
    report_path = project.path("report")
    atomic_write_text(report_path, report)
    return NewResult(project=project, verify=result,
                     selection=final_selection, report_path=report_path,
                     eda=eda_summary)
