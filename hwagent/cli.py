"""CLI: flat verbs `validate` / `rules` / `check` / `learn` / `search`.

Commands other than these are §9 verbs not yet implemented in this slice and
return exit code 3 so the help surface stays stable.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .board import load_board
from .errors import HwagentError, UsageError
from .knowledge import loader, rag
from .knowledge.defense import validate_proposal
from .knowledge.interface_check import check_path

STUB_COMMANDS = ["new", "revise", "verify", "export", "status", "board",
                 "parts", "restore", "sim", "review", "eval", "fw", "app"]


# --------------------------------------------------------------------- parser
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="hwagent", description="HardwareAgent (slice 1: knowledge + rules + RAG)")
    p.add_argument("--version", action="version", version=f"hwagent {__version__}")
    sub = p.add_subparsers(dest="cmd")

    v = sub.add_parser("validate", help="schema + evidence-gate + L2 reference validation")
    v.add_argument("paths", nargs="+")
    v.add_argument("--kind", default="auto",
                   choices=["auto", "knowledge", "rule", "spec", "board", "ledger", "proposal"])
    v.add_argument("--rules", nargs="+", default=None)
    v.add_argument("--board", default=None)
    v.add_argument("--json", action="store_true")
    v.add_argument("--strict", action="store_true")

    r = sub.add_parser("rules", help="list the rule catalog (provenance / evidence / status)")
    r.add_argument("--rules", nargs="+", default=["hardware-knowledge/interfaces"])
    r.add_argument("--group", default=None)
    r.add_argument("--executable", action="store_true")
    r.add_argument("--json", action="store_true")

    c = sub.add_parser("check", help="run interface-check on a board model")
    c.add_argument("board")
    c.add_argument("--rules", nargs="+", default=["hardware-knowledge/interfaces"])
    c.add_argument("--json", action="store_true")
    c.add_argument("--strict", action="store_true")
    c.add_argument("--fail-on", default="error", choices=["error", "warning", "info"])

    l = sub.add_parser("learn", help="ingest docs into the RAG store (text layer)")
    l.add_argument("sources", nargs="*")
    l.add_argument("--batch", default=None)
    l.add_argument("--store", default="knowledge_rag_store")
    l.add_argument("--json", action="store_true")
    l.add_argument("--status", action="store_true")

    s = sub.add_parser("search", help="BM25 search over the RAG store")
    s.add_argument("query")
    s.add_argument("--store", default="knowledge_rag_store")
    s.add_argument("--top", type=int, default=5)
    s.add_argument("--json", action="store_true")

    for name in STUB_COMMANDS:
        sp = sub.add_parser(name, help="(not available in slice 1)")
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


def cmd_stub(args) -> int:
    print(f"hwagent: '{args.cmd}' is not available in slice 1", file=sys.stderr)
    return 3


HANDLERS = {
    "validate": cmd_validate,
    "rules": cmd_rules,
    "check": cmd_check,
    "learn": cmd_learn,
    "search": cmd_search,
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
