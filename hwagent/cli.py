"""CLI: offline hardware pipeline verbs + knowledge/RAG verbs."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .board import load_board
from .config import load_config
from .errors import HwagentError, UsageError
from .fsutil import atomic_write_text
from .knowledge import loader, rag
from .knowledge.defense import validate_proposal
from .knowledge.interface_check import check_path
from .parts.catalog import Catalog
from .pipeline import create
from .project import Project
from .safety import restore
from .verify.loop import verify_project

STUB_COMMANDS = ["sim", "review", "eval"]


def _add_fw_parser(sub):
    fw = sub.add_parser("fw", help="ESS 固件生成/构建/检查/仿真/迁移")
    fws = fw.add_subparsers(dest="fw_cmd", required=True)

    p = fws.add_parser("init", help="生成 silicon.yaml + BSP/驱动/固件骨架")
    p.add_argument("project")
    p.add_argument("--mcu", required=True)
    p.add_argument("--spec", default=None)
    p.add_argument("--target", choices=["auto", "stm32", "esp32", "zephyr", "px4"],
                   default="auto")
    p.add_argument("--json", action="store_true")

    p = fws.add_parser("build", help="编译固件（arm-none-eabi-gcc）")
    p.add_argument("project")
    p.add_argument("--profile", choices=["target", "sim"], default="target")
    p.add_argument("--json", action="store_true")

    p = fws.add_parser("check", help="静态检查 0-error 门禁")
    p.add_argument("project")
    p.add_argument("--profile", choices=["target", "sim"], default="target")
    p.add_argument("--strict", action="store_true")
    p.add_argument("--json", action="store_true")

    p = fws.add_parser("test", help="运行同一测试套件（sim/host/hil）")
    p.add_argument("project")
    p.add_argument("--target", choices=["sim", "host", "hil"], default="sim")
    p.add_argument("--suite", default="tests/fw")
    p.add_argument("--json", action="store_true")

    p = fws.add_parser("migrate", help="换型迁移 + 回归")
    p.add_argument("project")
    p.add_argument("--to", required=True)
    p.add_argument("--clock-policy", choices=["preserve", "max"], default="preserve")
    p.add_argument("--target", choices=["stm32", "zephyr"], default="stm32")
    p.add_argument("--json", action="store_true")
    return fw


def _add_revise_parser(sub):
    rv = sub.add_parser("revise", help="增量改版（案例②）")
    rv.add_argument("project")
    rv.add_argument("prompt")
    rv.add_argument("--json", action="store_true")
    return rv


def _add_app_parser(sub):
    app = sub.add_parser("app", help="行业应用样机模板（演示级）")
    apps = app.add_subparsers(dest="app_cmd", required=True)
    n = apps.add_parser("new", help="生成行业样机骨架")
    n.add_argument("template", choices=["drone-fc", "ugv-av"])
    n.add_argument("-o", "--out", required=True)
    n.add_argument("--json", action="store_true")
    return app


def _add_s1_parser(sub):
    s1 = sub.add_parser("s1", help="S1：PX4 FMUv6X 参考工程 + ADIS16470 改版")
    s1s = s1.add_subparsers(dest="s1_cmd", required=True)
    n = s1s.add_parser("new")
    n.add_argument("-o", "--out", required=True)
    n.add_argument("--json", action="store_true")
    r = s1s.add_parser("revise")
    r.add_argument("project")
    r.add_argument("--json", action="store_true")
    return s1


# --------------------------------------------------------------------- parser
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="hwagent",
                                description="HardwareAgent (offline deterministic core)")
    p.add_argument("--version", action="version", version=f"hwagent {__version__}")
    sub = p.add_subparsers(dest="cmd")

    n = sub.add_parser("new", help="从构想生成工程（离线确定性核心）")
    n.add_argument("prompt")
    n.add_argument("-o", "--out", required=True)
    n.add_argument("--json", action="store_true")
    n.add_argument("--rules", action="append", default=None)
    n.add_argument("--catalog", default=None)
    n.add_argument("--no-llm", action="store_true")
    n.add_argument("--offline", action="store_true",
                   help="只运行离线确定性核心，不驱动嘉立创EDA")
    n.add_argument("--no-export", action="store_true",
                   help="不导出 Gerber/BOM/STEP 等制造文件")

    s = sub.add_parser("status", help="查看工程状态")
    s.add_argument("project")
    s.add_argument("--json", action="store_true")

    b = sub.add_parser("board", help="查看板级语义模型")
    b.add_argument("project")
    b.add_argument("--json", action="store_true")

    v = sub.add_parser("verify", help="闭环复验（默认驱动嘉立创EDA）")
    v.add_argument("project")
    v.add_argument("--json", action="store_true")
    v.add_argument("--rules", action="append", default=None)
    v.add_argument("--catalog", default=None)
    v.add_argument("--offline", action="store_true",
                   help="只运行离线确定性核心，不驱动嘉立创EDA")

    r = sub.add_parser("restore", help="回滚到 checkpoint")
    r.add_argument("project")
    r.add_argument("--to", required=True)
    r.add_argument("--json", action="store_true")

    pt = sub.add_parser("parts", help="器件目录查询（--live 走嘉立创EDA 在线库）")
    pt.add_argument("query", nargs="?", default=None)
    pt.add_argument("--lcsc", default=None)
    pt.add_argument("--catalog", default=None)
    pt.add_argument("--package", default=None)
    pt.add_argument("--live", action="store_true",
                    help="用嘉立创EDA 在线库实时搜索（只读，不改目录）")
    pt.add_argument("--json", action="store_true")

    _add_revise_parser(sub)
    _add_fw_parser(sub)
    _add_app_parser(sub)
    _add_s1_parser(sub)

    x = sub.add_parser("validate", help="schema + evidence-gate + L2 reference validation")
    x.add_argument("paths", nargs="+")
    x.add_argument("--kind", default="auto",
                   choices=["auto", "knowledge", "rule", "spec", "board", "ledger",
                            "proposal"])
    x.add_argument("--rules", nargs="+", default=None)
    x.add_argument("--board", default=None)
    x.add_argument("--json", action="store_true")
    x.add_argument("--strict", action="store_true")

    x = sub.add_parser("rules", help="list the rule catalog (provenance / evidence / status)")
    x.add_argument("--rules", nargs="+", default=["hardware-knowledge/interfaces"])
    x.add_argument("--group", default=None)
    x.add_argument("--executable", action="store_true")
    x.add_argument("--json", action="store_true")

    x = sub.add_parser("check", help="run interface-check on a board model")
    x.add_argument("board")
    x.add_argument("--rules", nargs="+", default=["hardware-knowledge/interfaces"])
    x.add_argument("--json", action="store_true")
    x.add_argument("--strict", action="store_true")
    x.add_argument("--fail-on", default="error", choices=["error", "warning", "info"])

    x = sub.add_parser("learn", help="ingest docs into the RAG store (text layer)")
    x.add_argument("sources", nargs="*")
    x.add_argument("--batch", default=None)
    x.add_argument("--store", default="knowledge_rag_store")
    x.add_argument("--json", action="store_true")
    x.add_argument("--status", action="store_true")

    x = sub.add_parser("search", help="BM25 search over the RAG store")
    x.add_argument("query")
    x.add_argument("--store", default="knowledge_rag_store")
    x.add_argument("--top", type=int, default=5)
    x.add_argument("--json", action="store_true")

    e = sub.add_parser("export", help="导出 Gerber/BOM/坐标/STEP/预览图（离线回退 Protel 网表）")
    e.add_argument("project")
    e.add_argument("--all", action="store_true",
                   help="导出全部制造文件（当前为默认行为）")
    e.add_argument("--netlist", default="protel", choices=["protel"],
                   help="离线回退网表格式")
    e.add_argument("--json", action="store_true")

    for name in STUB_COMMANDS:
        sp = sub.add_parser(name, help="(not available in this slice)")
        sp.add_argument("rest", nargs=argparse.REMAINDER)
    return p


# --------------------------------------------------------------------- helpers
def _kind_match(kind, kfilter: str) -> bool:
    if not kfilter or kfilter == "auto":
        return True
    if kfilter == "knowledge":
        return kind in loader.KNOWLEDGE_KINDS
    if kfilter == "board":
        return kind in ("board-model", "board-record")
    return kind == kfilter


def _emit(payload, as_json: bool, human_fn) -> None:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        human_fn(payload)


def _print_table(title, columns, rows) -> None:
    """Render a table with rich when installed, else plain aligned text."""
    try:
        from rich.console import Console
        from rich.table import Table
    except Exception:
        table = [columns] + rows
        widths = [max(len(str(r[i])) for r in table) for i in range(len(columns))]
        for row in table:
            print("  ".join(str(cell).ljust(w) for cell, w in zip(row, widths)))
        return
    t = Table(title=title)
    for c in columns:
        t.add_column(c, overflow="fold")
    for r in rows:
        t.add_row(*[str(x) for x in r])
    Console().print(t)


# --------------------------------------------------------------------- commands
def cmd_new(args) -> int:
    cfg = load_config()
    if args.catalog:
        cfg = type(cfg)(**{**cfg.__dict__, "parts_catalog": args.catalog})
    if args.rules:
        cfg = type(cfg)(**{**cfg.__dict__, "rules_dir": args.rules[-1]})
    if args.no_llm:
        cfg = type(cfg)(base_url=None, api_key=None, model=cfg.model,
                        rules_dir=cfg.rules_dir,
                        parts_catalog=cfg.parts_catalog)
    res = create(args.prompt, args.out, cfg,
                 use_eda=not args.offline,
                 export_artifacts=not args.no_export)
    payload = res.summary()

    def human(p):
        print(f"工程: {p['project']['root']}")
        print(f"器件: {p['project']['instances']}  网络: {p['project']['nets']}  "
              f"锁定约束: {p['project']['locked_constraints']}")
        print(f"验证: {'通过' if p['verify']['passed'] else '未通过'}  "
              f"完整: {p['verify']['complete']}  轮次: {p['verify']['rounds']}")
        for c in p["verify"]["checks"]:
            print(f"  {c['status']:10s} {c['name']}")
        eda = p.get("eda") or {}
        if eda.get("used_eda"):
            print(f"EDA: {eda.get('uuid')}  自布走线 {eda.get('own_tracks')}  "
                  f"自布过孔 {eda.get('own_vias')}  总走线 {eda.get('tracks')}  "
                  f"总过孔 {eda.get('vias')}  编辑器回退: "
                  f"{eda.get('used_editor_fallback')}")
        elif eda.get("degraded"):
            print(f"EDA: 未使用（{eda['degraded']}）")
        if eda.get("failure"):
            print(f"EDA 构建失败: {eda['failure']}")
        if eda.get("export_error"):
            print(f"EDA 导出失败: {eda['export_error']}")
        print(f"报告: {p['report']}")

    _emit(payload, args.json, human)
    return 0 if res.verify.passed else 1


def cmd_status(args) -> int:
    s = Project.load(args.project).status()
    _emit(s, args.json,
          lambda p: print(json.dumps(p, ensure_ascii=False, indent=2)))
    return 0


def cmd_board(args) -> int:
    doc = Project.load(args.project).read_doc("board")
    payload = {"instances": len(doc.get("instances", {})),
               "nets": len(doc.get("nets", {})),
               "board": doc.get("board", {}),
               "nets_detail": {n: len(m) for n, m in doc.get("nets", {}).items()}}
    _emit(payload, args.json,
          lambda p: print(json.dumps(p, ensure_ascii=False, indent=2)))
    return 0


def cmd_verify(args) -> int:
    from .report.html import render_report
    from .verify.loop import selection_from_board
    project = Project.load(args.project)
    cfg = load_config()
    catalog_path = args.catalog or cfg.parts_catalog
    rules = args.rules or [cfg.rules_dir]
    catalog = Catalog.load(catalog_path)
    try:
        loaded_rules = loader.load_rules(rules)
        rule_stats = {"loaded": len(loaded_rules),
                      "executable": len(loader.executable_rules(loaded_rules))}
    except Exception:  # noqa: BLE001 - malformed rules must not break reporting
        rule_stats = {}

    # Default to driving the editor when the project has an .eprj3 and the CLI
    # is installed. Only an explicit --offline (or an unavailable adapter)
    # falls back to deterministic-only checks, and that omission is recorded
    # in the payload rather than silently downgrading a live-verified project.
    folder = project.root / "project.eprj3"
    eda_file = next(folder.glob("*.eprj3"), None) if folder.is_dir() else None
    offline = bool(getattr(args, "offline", False))
    adapter = None
    eda_project = None
    session = None
    eda_live = False
    eda_reason = None
    try:
        if offline:
            eda_reason = "offline"
        elif eda_file is None:
            eda_reason = "no_eprj3"
        else:
            from .eda.lceda import LcedaAdapter
            from .eda.project import EdaProject
            adapter = LcedaAdapter()
            if not getattr(adapter, "available", False):
                eda_reason = "adapter_unavailable"
                adapter = None
            else:
                session = adapter.open(eda_file)
                eda_project = EdaProject(folder, eda_file, "", session, {}, {}, {})
                eda_live = True
        result = verify_project(project, rules, catalog,
                                adapter=adapter, eda_project=eda_project)
    finally:
        if session is not None:
            adapter.close(session)

    project.write_json("verify.json", result.to_dict())
    board = project.read_doc("board")
    ledger = project.read_doc("constraints")
    selection = result.final_selection or selection_from_board(board, catalog)
    html = render_report(title=f"{project.name} · hwagent",
                         verify=result.to_dict(), board=board, ledger=ledger,
                         bom=selection.bom(),
                         assumptions=board.get("assumptions", []),
                         rule_stats=rule_stats)
    atomic_write_text(project.path("report"), html)
    payload = result.to_dict()
    payload["eda"] = eda_live
    if not eda_live:
        payload["eda_status"] = eda_reason or "unavailable"
    _emit(payload, args.json,
          lambda p: print(json.dumps(p, ensure_ascii=False, indent=2)))
    return 0 if result.passed else 1


def cmd_restore(args) -> int:
    log = restore(args.project, args.to)
    _emit({"command": "restore", **log}, args.json,
          lambda p: print(f"已回滚 {len(p['files'])} 个文件"))
    return 0


def _cmd_parts_live(args) -> int:
    from .errors import HwagentError
    from .parts.live import LcedaLibQuery

    if not args.lcsc and not args.query:
        raise UsageError("需要关键词或 --lcsc")
    q = LcedaLibQuery()
    try:
        q.open()
        if args.lcsc:
            part = q.by_lcsc(args.lcsc)
            payload = {"command": "parts", "live": True, "lcsc": args.lcsc,
                       "found": part is not None, "part": part}
        else:
            rows = q.search(args.query)
            if args.package:
                needle = args.package.lower()
                rows = [r for r in rows
                        if needle in str(r.get("package") or "").lower()]
            payload = {"command": "parts", "live": True, "query": args.query,
                       "package": args.package, "count": len(rows), "results": rows}
    except Exception as e:  # noqa: BLE001 - surface live failure as domain error
        raise HwagentError(f"在线库查询失败: {e}") from e
    finally:
        q.close()
    _emit(payload, args.json,
          lambda p: print(json.dumps(p, ensure_ascii=False, indent=2)))
    return 0


def cmd_parts(args) -> int:
    cfg = load_config()
    if getattr(args, "live", False):
        return _cmd_parts_live(args)
    catalog = Catalog.load(args.catalog or cfg.parts_catalog)
    if args.lcsc:
        part = catalog.by_lcsc(args.lcsc)
        if part is None:
            raise UsageError(f"目录中没有 {args.lcsc}")
        _emit({"command": "parts", "part": part}, args.json,
              lambda p: print(json.dumps(p, ensure_ascii=False, indent=2)))
        return 0
    if not args.query:
        raise UsageError("需要关键词或 --lcsc")
    rows = [{"key": p["key"], "lcsc": p["lcsc"], "mpn": p["mpn"],
             "package": p["package"], "price_cny": p["price_cny"],
             "price_source": p["price_source"], "verified_at": p["verified_at"]}
            for p in catalog.search(args.query)]
    payload = {"command": "parts", "count": len(rows), "results": rows}
    _emit(payload, args.json,
          lambda p: print(json.dumps(p, ensure_ascii=False, indent=2)))
    return 0


def cmd_validate(args) -> int:
    if args.kind == "proposal":
        return _validate_proposals(args)
    results = []
    ok = True
    for f in loader.iter_files(args.paths):
        doc = loader.load_file(f)
        if doc is None:
            continue
        kind = loader.detect_kind(doc, f)
        if not _kind_match(kind, args.kind):
            continue
        try:
            loader.validate_doc(doc, kind)
            results.append({"path": str(f), "kind": kind, "valid": True,
                            "executable": loader.is_executable(doc, kind),
                            "evidence": loader.get_evidence(doc), "errors": []})
        except HwagentError as e:
            ok = False
            results.append({"path": str(f), "kind": kind, "valid": False,
                            "executable": False, "evidence": None, "errors": [str(e)]})
    payload = {"command": "validate", "results": results,
               "summary": {"total": len(results), "invalid": sum(1 for r in results if not r["valid"])}}

    def human(p):
        rows = [["OK" if r["valid"] else "FAIL", str(r["kind"]), str(r["executable"]),
                 str(r["evidence"]), r["path"], "; ".join(r["errors"])] for r in p["results"]]
        _print_table("validate", ["ok", "kind", "exec", "evidence", "path", "errors"], rows)
        print(f"\n{p['summary']['total']} file(s); {p['summary']['invalid']} invalid")

    _emit(payload, args.json, human)
    if args.strict and any(r["executable"] is False and r["valid"] for r in results):
        # strict: non-executable evidence artifacts are treated as failures
        ok = False
    return 0 if ok else 1


def _validate_proposals(args) -> int:
    rules = loader.load_rules(args.rules) if args.rules else []
    board = load_board(args.board) if args.board else None
    results, ok = [], True
    for f in loader.iter_files(args.paths):
        doc = loader.load_file(f)
        if doc is None:
            continue
        try:
            loader.validate_doc(doc, "proposal")
            errs = validate_proposal(doc, rules, board)
            if errs:
                ok = False
            results.append({"path": str(f), "kind": "proposal", "valid": not errs,
                            "executable": False, "evidence": None, "errors": errs})
        except HwagentError as e:
            ok = False
            results.append({"path": str(f), "kind": "proposal", "valid": False,
                            "executable": False, "evidence": None, "errors": [str(e)]})
    payload = {"command": "validate", "results": results,
               "summary": {"total": len(results), "invalid": sum(1 for r in results if not r["valid"])}}

    def human(p):
        for r in p["results"]:
            print(f"{'ACCEPT' if r['valid'] else 'REJECT'} {r['path']}")
            for e in r["errors"]:
                print("      ", e)

    _emit(payload, args.json, human)
    return 0 if ok else 1


def cmd_rules(args) -> int:
    rules = loader.load_rules(args.rules)
    if args.group:
        rules = [r for r in rules if r.get("group") == args.group]
    if args.executable:
        rules = loader.executable_rules(rules)
    rows = [{
        "id": r.get("id"), "group": r.get("group"),
        "applies_to": r.get("applies_to"), "evidence": r.get("evidence"),
        "verification_status": r.get("verification_status"),
        "severity": r.get("severity", "error"),
        "executable": loader.is_executable(r, "rule"),
        "check_op": (r.get("check") or {}).get("op"),
    } for r in rules]
    payload = {"command": "rules", "count": len(rows), "rules": rows}

    def human(p):
        rows = [["+" if x["executable"] else ".", x["id"], str(x["group"]),
                 str(x["evidence"]), str(x["verification_status"]), str(x["check_op"])]
                for x in p["rules"]]
        _print_table("rules", ["exe", "id", "group", "evidence", "status", "op"], rows)
        print(f"\n{p['count']} rule(s)")

    _emit(payload, args.json, human)
    return 0


def cmd_check(args) -> int:
    board = load_board(args.board)
    res = check_path(board, args.rules, fail_on=args.fail_on)
    failed = not res["summary"]["pass"]
    if args.strict and res["skipped"]:
        failed = True
    payload = {"command": "check", "board": args.board, "rules_source": res["rules_source"],
               "summary": res["summary"], "findings": res["findings"], "skipped": res["skipped"]}

    def human(p):
        rows = []
        for f in p["findings"]:
            alt = "; ".join(str(a) for a in (f.get("alternatives") or []))
            rows.append([f["severity"], f["rule_id"], str(f["scope"]), f["explanation"],
                         f["evidence"]["level"], alt])
        _print_table("findings", ["sev", "rule", "scope", "explanation", "evidence", "alternatives"], rows)
        s = p["summary"]
        print(f"\n{s['evaluated']}/{s['executable']} executable rules run; "
              f"{s['violations']} violation(s) ({s['errors']} error, {s['warnings']} warning); "
              f"{s['skipped']} skipped; {'PASS' if s['pass'] else 'FAIL'}")

    _emit(payload, args.json, human)
    return 0 if not failed else 1


def cmd_learn(args) -> int:
    if args.status:
        store = rag.RagStore(args.store)
        print(f"store={args.store} chunks={store.count()}")
        return 0
    sources = list(args.sources)
    if args.batch:
        for line in Path(args.batch).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                sources.append(line)
    if not sources:
        raise UsageError("no sources given")
    report = rag.learn_sources(sources, args.store)

    def human(p):
        print(f"ingested={p['ingested']} chunks={p['chunks']} duplicates={p['duplicates']} "
              f"skipped={len(p['skipped'])}")
        for s in p["skipped"]:
            print(f"  SKIP {s['uri']}: {s['reason']}")

    _emit(report, args.json, human)
    return 0


def cmd_search(args) -> int:
    store = rag.RagStore(args.store)
    hits = rag.search(store, args.query, args.top)

    def human(p):
        if not p:
            print("(no hits)")
            return
        for h in p:
            c = h["citation"]
            print(f"#{h['rank']} score={h['score']} [{c['evidence']}] {c['uri']} ({c['locator']}) "
                  f"hash={c['content_hash'][:10]}")
            snippet = h["text"].replace("\n", " ")
            print(f"   {snippet[:200]}")

    _emit(hits, args.json, human)
    return 0


def cmd_revise(args) -> int:
    from .revise import revise
    project = Project.load(args.project)
    res = revise(project, args.prompt, load_config())
    _emit(res.summary(), args.json,
          lambda p: print(f"修订完成: {'通过' if p['verify']['passed'] else '未通过'}"))
    return 0 if res.verify.passed else 1


def cmd_export(args) -> int:
    from .eda.base import EdaError
    from .eda.export import export_all
    from .eda.lceda import LcedaAdapter
    from .eda.project import EdaProject
    from .netlist import to_protel

    project = Project.load(args.project)
    folder = project.root / "project.eprj3"
    eda_file = next(folder.glob("*.eprj3"), None) if folder.is_dir() else None
    payload = {"command": "export", "eda": False}
    adapter = LcedaAdapter()
    if eda_file is not None and adapter.available:
        session = None
        try:
            try:
                # open() is inside the guarded region so a live-path EdaError
                # also emits the structured payload under --json.
                session = adapter.open(eda_file)
                eda = EdaProject(folder, eda_file, "", session, {}, {}, {})
                payload.update(export_all(adapter, eda, project.root))
                payload["eda"] = True
            except EdaError as e:
                # Domain failure: emit a structured payload under --json, then
                # let main() report the error and map it to exit code 1.
                if args.json:
                    print(json.dumps({"command": "export", "error": str(e)},
                                     ensure_ascii=False, indent=2))
                raise
        finally:
            if session is not None:
                adapter.close(session)
    else:
        netlist = project.read_json("netlist")
        unverified = ["嘉立创EDA 未安装或无 project.eprj3；仅导出 Protel 网表"]
        if not isinstance(netlist, dict) or not netlist.get("nets"):
            netlist = {"nets": {}}
            unverified.append("netlist.json 缺失或为空")
        out = project.root / f"netlist.{args.netlist}"
        atomic_write_text(out, to_protel(netlist))
        payload["netlist"] = out.name
        payload["unverified"] = unverified

    def human(p):
        if p["eda"]:
            for s in p.get("saved", []):
                print(f"已导出 {s['name']} ({s.get('size', 0)} bytes)")
        else:
            print(f"已导出 {p['netlist']}")
            for u in p.get("unverified", []):
                print(f"UNVERIFIED: {u}")

    _emit(payload, args.json, human)
    return 0


def _cmd_fw(args) -> int:
    from .ess.commands import cmd_fw
    return cmd_fw(args)


def _cmd_app(args) -> int:
    from .ess.commands import cmd_app
    return cmd_app(args)


def _cmd_s1(args) -> int:
    from .ess.commands import cmd_s1
    return cmd_s1(args)


def cmd_stub(args) -> int:
    print(f"hwagent: '{args.cmd}' is not available in this slice",
          file=sys.stderr)
    return 3


HANDLERS = {
    "new": cmd_new,
    "status": cmd_status,
    "board": cmd_board,
    "verify": cmd_verify,
    "restore": cmd_restore,
    "parts": cmd_parts,
    "validate": cmd_validate,
    "rules": cmd_rules,
    "check": cmd_check,
    "learn": cmd_learn,
    "search": cmd_search,
    "revise": cmd_revise,
    "export": cmd_export,
    "fw": _cmd_fw,
    "app": _cmd_app,
    "s1": _cmd_s1,
    **{name: cmd_stub for name in STUB_COMMANDS},
}


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.cmd:
        parser.print_help()
        return 2
    try:
        return HANDLERS[args.cmd](args)
    except HwagentError as e:
        print(f"hwagent: error: {e}", file=sys.stderr)
        return e.exit_code
    except Exception as e:  # noqa: BLE001
        print(f"hwagent: error: {type(e).__name__}: {e}", file=sys.stderr)
        return 2


def entry():
    sys.exit(main())
