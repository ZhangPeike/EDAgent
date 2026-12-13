"""≤3-round verify loop. Never reports a pass for an unexecuted check."""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field

import yaml

from ..circuits.base import PartReq
from ..errors import DesignError
from ..knowledge.interface_check import check_path
from ..knowledge import loader
from ..ledger import locked_constraints, validate_ledger
from ..netlist import validate_consistency
from ..parts.catalog import Catalog
from ..parts.selector import Selection, SelectedPart
from ..project import Project
from ..safety import apply_files
from .repairs import repair_cost, repair_decoupling


@dataclass
class CheckResult:
    name: str
    status: str            # pass | fail | unverified
    details: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"name": self.name, "status": self.status,
                "details": self.details}


@dataclass
class VerifyResult:
    passed: bool
    complete: bool
    rounds: int
    checks: list[CheckResult]
    findings: list[dict]
    repairs: list[dict]
    metrics: dict
    unverified: list[str]
    final_selection: Selection | None = None

    def to_dict(self) -> dict:
        return {"passed": self.passed, "complete": self.complete,
                "rounds": self.rounds,
                "checks": [c.to_dict() for c in self.checks],
                "findings": self.findings, "repairs": self.repairs,
                "metrics": self.metrics, "unverified": self.unverified}


def selection_from_board(board_doc: dict, catalog: Catalog) -> Selection:
    parts: dict[str, SelectedPart] = {}
    for ref, inst in board_doc.get("instances", {}).items():
        lcsc = inst.get("lcsc")
        if not lcsc:
            raise DesignError(f"器件 {ref} 缺少 LCSC 料号，无法重建选型")
        part = catalog.by_lcsc(lcsc)
        if part is None:
            raise DesignError(f"器件 {ref} 的 LCSC {lcsc} 不在器件目录中")
        req = PartReq(ref=ref, key=part["key"], kind=inst.get("kind", part["kind"]),
                      value=inst.get("value"), role=inst.get("role"))
        others = [catalog.get(k) for k in part.get("alternatives", [])]
        parts[ref] = SelectedPart(req, part, others)
    return Selection(parts, [])


def _netlist_from_board(board_doc: dict) -> dict:
    """Regenerate the netlist artifact from the board model (same shape as build)."""
    instances = board_doc.get("instances") or {}
    nets = board_doc.get("nets") or {}
    pin_map: dict[str, dict[str, str]] = {}
    for ref in instances:
        pins: dict[str, str] = {}
        for net, members in nets.items():
            for member in members:
                member_ref, _, pin = member.partition(".")
                if member_ref == ref and pin:
                    pins[pin] = net
        pin_map[ref] = pins
    return {
        "refs": {r: {"lcsc": i.get("lcsc"), "mpn": i.get("mpn"),
                     "package": i.get("package"), "value": i.get("value")}
                 for r, i in instances.items()},
        "nets": nets,
        "pin_map": pin_map,
        "nc_pins": board_doc.get("nc_pins") or [],
    }


def _persist_cost_repair(project: Project, board_doc: dict,
                         new_sel: Selection, changes: list[dict]) -> None:
    """Write a cost swap through to board.yaml + netlist.json atomically."""
    board = copy.deepcopy(board_doc)
    instances = board.get("instances") or {}
    for change in changes:
        ref = change["ref"]
        inst = instances.get(ref)
        sel = new_sel.parts.get(ref)
        if not isinstance(inst, dict) or sel is None:
            continue
        part = sel.part
        inst["lcsc"] = part["lcsc"]
        inst["mpn"] = part["mpn"]
        inst["package"] = part["package"]
        inst["value"] = part.get("value") or part["mpn"]
        # Drop stale cached electrical metadata so checks parse the new value.
        inst.pop("value_ohm", None)
        inst.pop("value_nF", None)
        if part.get("device_uuid"):
            inst["device_uuid"] = part["device_uuid"]
        else:
            inst.pop("device_uuid", None)
    files = {
        "board.yaml": yaml.safe_dump(board, allow_unicode=True, sort_keys=False),
        "netlist.json": json.dumps(_netlist_from_board(board),
                                   ensure_ascii=False, indent=2),
    }
    apply_files(project.root, files, "verify-repair-cost",
                validator=lambda staging: loader.validate_doc(
                    loader.load_file(staging / "board.yaml"), "board-model"))


def _metrics(board_doc: dict, selection: Selection) -> dict:
    outline = (board_doc.get("board") or {}).get("outline") or {}
    w = float(outline.get("width_mm", 0))
    h = float(outline.get("height_mm", 0))
    caps = {r["name"]: r.get("capacity_ma") for r in
            ((board_doc.get("supply") or {}).get("rails") or [])}
    usage: dict[str, float] = {}
    for inst in board_doc.get("instances", {}).values():
        rail, cur = inst.get("rail"), inst.get("current_ma")
        if rail and cur is not None:
            usage[rail] = usage.get(rail, 0.0) + float(cur)
    estimates = sorted({s.part["lcsc"] for s in selection.parts.values()
                        if s.part.get("price_source") != "verified"})
    return {"cost_cny": selection.total_cost_cny(),
            "cost_estimate_for": estimates,
            "area_mm2": round(w * h, 2),
            "rail_usage_ma": usage,
            "rail_capacity_ma": caps}


def _run_checks(project: Project, rules_paths, catalog: Catalog,
                selection: Selection, adapter) -> tuple[list[CheckResult], list[dict]]:
    checks: list[CheckResult] = []
    findings: list[dict] = []
    try:
        for key, kind in (("requirements", "spec"), ("board", "board-model"),
                          ("constraints", "ledger")):
            doc = project.read_doc(key)
            loader.validate_doc(doc, kind)
        checks.append(CheckResult("schema", "pass"))
    except Exception as e:  # noqa: BLE001
        checks.append(CheckResult("schema", "fail", [str(e)]))
        return checks, findings

    board = project.read_doc("board")
    from ..board import board_from_dict
    try:
        check = check_path(board_from_dict(board), rules_paths)
        findings = check["findings"]
        summary = check.get("summary") or {}
        problems: list[str] = []
        if (summary.get("rules_loaded", 0) == 0
                or summary.get("executable", 0) == 0
                or summary.get("evaluated", 0) == 0):
            problems.append(
                "没有可执行规则："
                f"rules_loaded={summary.get('rules_loaded', 0)}, "
                f"executable={summary.get('executable', 0)}, "
                f"evaluated={summary.get('evaluated', 0)}")
        op_errors = [s for s in (check.get("skipped") or [])
                     if str(s.get("reason", "")).startswith("op error")]
        if op_errors:
            problems.append("规则执行失败: " + "; ".join(
                f"{s.get('rule_id')} ({s.get('reason')})" for s in op_errors))
        # Non-executable evidence skips are expected and do not fail.
        status = "pass" if (summary.get("pass") and not problems) else "fail"
        checks.append(CheckResult("interface_check", status,
                                  [f["rule_id"] for f in findings] + problems))
    except Exception as e:  # noqa: BLE001
        checks.append(CheckResult("interface_check", "fail", [str(e)]))

    errors = validate_consistency(board, catalog)
    checks.append(CheckResult("netlist_consistency",
                              "pass" if not errors else "fail", errors))
    return checks, findings


def _locked_equal(locked, actual) -> bool:
    if isinstance(locked, (int, float)) or isinstance(actual, (int, float)):
        try:
            return float(locked) == float(actual)
        except (TypeError, ValueError):
            return locked == actual
    return locked == actual


def _locked_failures(ledger: dict, board: dict) -> list[str]:
    """Diff every locked constraint against the current board model."""
    failures: list[str] = []
    board_model = board.get("board") or {}
    outline = board_model.get("outline") or {}
    for c in locked_constraints(ledger):
        ctype = c.get("type")
        value = c.get("value") or {}
        cid = c.get("id")
        if ctype == "board_outline":
            # Compare every key the lock states; a missing key on the board is
            # a violation, not a silent pass.
            bad = [k for k in value
                   if k not in outline or not _locked_equal(value[k], outline[k])]
            if bad:
                failures.append(f"{cid}: board_outline 被修改 ({','.join(bad)}): {outline}")
        elif ctype == "layer_count":
            if not _locked_equal(value.get("layers"), board_model.get("layers")):
                failures.append(
                    f"{cid}: layer_count 被修改: {board_model.get('layers')}")
        elif ctype == "component_selection":
            ref = value.get("ref")
            inst = (board.get("instances") or {}).get(ref) or {}
            if inst.get("lcsc") != value.get("lcsc"):
                failures.append(
                    f"{cid}: component_selection 被修改: {ref} -> {inst.get('lcsc')}")
        else:
            failures.append(f"{cid}: 锁定约束类型无法校验: {ctype}")
    return failures


_EDA_UNVERIFIED_LABELS = {
    "eda_erc": "ERC (嘉立创EDA)",
    "eda_drc": "DRC (嘉立创EDA)",
    "eda_dfm": "DFM (嘉立创EDA)",
    "eda_netlist_error": "Netlist Error（headless importChanges 已知限制）",
    "eda_netlist_compare": "网表比对",
    "eda_ratlines": "未布通飞线",
}


def _detail_str(detail) -> str:
    """Check details are free-form offline strings + editor dicts; the HTML/JSON
    report wants text, so render dicts as compact JSON."""
    if isinstance(detail, str):
        return detail
    return json.dumps(detail, ensure_ascii=False, sort_keys=True)


def _with_eda(result: VerifyResult, project: Project, adapter,
              eda_project) -> VerifyResult:
    """Append editor verdicts to a completed offline result.

    Runs only when a live adapter and project are supplied. Any editor `fail`
    vetoes `passed`; a check that could not run (e.g. DFM on a private build)
    stays `unverified` and is never counted as a pass.
    """
    if adapter is None or eda_project is None:
        return result
    from ..eda.checks import run_eda_checks
    eda_checks = run_eda_checks(adapter, eda_project, project.read_doc("board"))
    for c in eda_checks:
        result.checks.append(CheckResult(c.name, c.status(),
                                         [_detail_str(d) for d in c.details]))
        label = _EDA_UNVERIFIED_LABELS.get(c.name, c.name)
        if c.status() == "fail":
            result.passed = False
        # A pass/fail clears the label; unverified keeps it exactly once (the
        # pre-seeded Chinese labels already exist, so don't add machine names).
        result.unverified = [u for u in result.unverified if u != label]
        if c.status() == "unverified":
            result.unverified.append(label)
    result.complete = not result.unverified
    return result


def verify_project(project: Project, rules_paths, catalog: Catalog,
                   selection: Selection | None = None,
                   adapter=None, eda_project=None,
                   max_rounds: int = 3) -> VerifyResult:
    if max_rounds < 1:
        raise ValueError("max_rounds must be >= 1")
    repairs: list[dict] = []
    unverified = ["ERC (嘉立创EDA)", "DRC (嘉立创EDA)",
                  "DFM (嘉立创EDA)", "Gerber/BOM 导出 (嘉立创EDA)"]
    last_checks: list[CheckResult] = []
    last_findings: list[dict] = []
    last_metrics: dict = {}
    if selection is None:
        try:
            selection = selection_from_board(project.read_doc("board"), catalog)
        except Exception as e:  # noqa: BLE001 - schema-stage failure, report it
            return VerifyResult(passed=False, complete=False, rounds=1,
                                checks=[CheckResult("schema", "fail", [str(e)])],
                                findings=[], repairs=repairs, metrics={},
                                unverified=unverified)

    for round_no in range(1, max_rounds + 1):
        checks, findings = _run_checks(project, rules_paths, catalog,
                                       selection, adapter)
        if any(c.name == "schema" and c.status == "fail" for c in checks):
            # A malformed document invalidates every later read: stop here.
            return VerifyResult(False, False, round_no, checks, findings,
                                repairs, {}, unverified, selection)
        board = project.read_doc("board")
        metrics = _metrics(board, selection)
        limit = None
        for c in project.read_doc("constraints").get("constraints", []):
            if c.get("type") == "cost_limit":
                limit = float((c.get("value") or {}).get("cny"))
        if limit is None and "cost limit 未配置" not in unverified:
            unverified.append("cost limit 未配置")
        if limit is not None and metrics["cost_cny"] > limit:
            checks.append(CheckResult("cost", "fail",
                                      [f"{metrics['cost_cny']} > {limit}"]))
        else:
            checks.append(CheckResult("cost", "pass" if limit is not None else "unverified"))
        spec = project.read_doc("requirements")["spec"]
        max_mm = spec["dimensions"]["max_mm"]
        if metrics["area_mm2"] > float(max_mm[0]) * float(max_mm[1]):
            checks.append(CheckResult("area", "fail", [str(metrics["area_mm2"])]))
        else:
            checks.append(CheckResult("area", "pass"))
        for rail, used in metrics["rail_usage_ma"].items():
            cap = metrics["rail_capacity_ma"].get(rail)
            if cap is not None and used > float(cap):
                checks.append(CheckResult(f"rail:{rail}", "fail",
                                          [f"{used} > {cap}"]))
        ledger = project.read_doc("constraints")
        try:
            validate_ledger(ledger)
            failures = _locked_failures(ledger, board)
            if failures:
                checks.append(CheckResult("locked_constraints", "fail", failures))
            else:
                checks.append(CheckResult("locked_constraints", "pass"))
        except Exception as e:  # noqa: BLE001
            checks.append(CheckResult("locked_constraints", "fail", [str(e)]))

        last_checks, last_findings, last_metrics = checks, findings, metrics
        if not any(c.status == "fail" for c in checks):
            return _with_eda(
                VerifyResult(True, False, round_no, checks, findings,
                             repairs, metrics, unverified, selection),
                project, adapter, eda_project)

        if round_no == max_rounds:
            break
        repaired = repair_decoupling(board, findings)
        if repaired is not None:
            apply_files(project.root,
                        {"board.yaml": yaml.safe_dump(repaired, allow_unicode=True,
                                                      sort_keys=False)},
                        "verify-repair-decoupling")
            repairs.append({"kind": "add_decoupling", "round": round_no})
            continue
        if limit is not None and metrics["cost_cny"] > limit:
            new_sel = repair_cost(selection, limit)
            if new_sel is not None:
                old = selection.parts
                new = new_sel.parts
                changes = [{"ref": r,
                            "old_lcsc": old[r].part["lcsc"],
                            "new_lcsc": new[r].part["lcsc"]}
                           for r in new
                           if r in old and old[r].part["lcsc"] != new[r].part["lcsc"]]
                if changes:
                    # Persist the swap so round 2 and later `verify` runs read the
                    # same board the in-memory selection describes.
                    _persist_cost_repair(project, board, new_sel, changes)
                    selection = new_sel
                    repairs.append({"kind": "swap_part", "round": round_no,
                                    "changes": changes,
                                    "new_cost": new_sel.total_cost_cny()})
                    continue
        break

    return _with_eda(
        VerifyResult(False, False, round_no, last_checks, last_findings,
                     repairs, last_metrics, unverified, selection),
        project, adapter, eda_project)
