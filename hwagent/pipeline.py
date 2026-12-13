"""`hwagent new` orchestration (offline deterministic core)."""
from __future__ import annotations

import json
from dataclasses import dataclass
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
from .verify.loop import VerifyResult, verify_project


@dataclass
class NewResult:
    project: Project
    verify: VerifyResult
    selection: Selection
    report_path: Path

    def summary(self) -> dict:
        return {"command": "new",
                "project": self.project.status(),
                "verify": self.verify.to_dict(),
                "report": str(self.report_path)}


def _name_from_path(out: Path) -> str:
    return out.name or "board"


def create(prompt: str, out_dir: str | Path, cfg: Config,
           adapter=None) -> NewResult:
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
    result = verify_project(project, [cfg.rules_dir], catalog,
                            selection=selection, adapter=adapter)
    project.write_json("verify.json", result.to_dict())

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
                     selection=final_selection, report_path=report_path)
