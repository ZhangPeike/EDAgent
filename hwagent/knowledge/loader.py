"""Knowledge/rule loading with JSON-Schema validation and an evidence gate.

Design rules:
- Every knowledge artifact must carry provenance (`source.evidence`,
  `standard.evidence`, or top-level `evidence` for rules).
- `inferred` / `proposed` are valid *artifacts* but are NEVER executable constraints.
- Rules additionally need `verification_status` in {verified, tested} to be executable.
"""
from __future__ import annotations

import json
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

from ..errors import SchemaError

SCHEMA_DIR = Path(__file__).resolve().parent.parent / "schema"

EXECUTABLE_EVIDENCE = {"datasheet-backed", "application-note-backed", "verified-by-build"}
ALL_EVIDENCE = EXECUTABLE_EVIDENCE | {"inferred", "proposed"}

KNOWLEDGE_KINDS = {
    "board-record", "circuit-record", "component-record",
    "standard-record", "template-record", "knowledge",
    "stackup", "verification-record",
}

KIND_TO_SCHEMA = {
    "board-record": "knowledge",
    "circuit-record": "knowledge",
    "component-record": "knowledge",
    "standard-record": "knowledge",
    "template-record": "knowledge",
    "knowledge": "knowledge",
    "rule": "rule",
    "rule-set": "rule-set",
    "board-model": "board-model",
    "spec": "spec",
    "ledger": "ledger",
    "proposal": "proposal",
    "silicon": "silicon",
    "firmware-spec": "firmware-spec",
    "stackup": "stackup",
    "verification-record": "verification-record",
}

_SCHEMA_CACHE: dict[str, dict] = {}


def load_schema(name: str) -> dict:
    if name not in _SCHEMA_CACHE:
        with open(SCHEMA_DIR / f"{name}.json", encoding="utf-8") as f:
            _SCHEMA_CACHE[name] = json.load(f)
    return _SCHEMA_CACHE[name]


def detect_kind(doc: dict, path: str | Path = "") -> str | None:
    if not isinstance(doc, dict):
        return None
    k = doc.get("kind")
    if k:
        return k
    if "rules" in doc:
        return "rule-set"
    if "id" in doc and "check" in doc:
        return "rule"
    if "spec" in doc:
        return "spec"
    if "constraints" in doc:
        return "ledger"
    if "stackup" in doc:
        return "stackup"
    if "verification" in doc and "board" in doc:
        return "verification-record"
    if "board" in doc:
        return "board-model" if isinstance(doc.get("board"), dict) else "board-record"
    if "circuit" in doc:
        return "circuit-record"
    if "part" in doc:
        return "component-record"
    if "standard" in doc:
        return "standard-record"
    if "template" in doc:
        return "template-record"
    if "claim_type" in doc:
        return "proposal"
    return None


def get_evidence(doc: dict) -> str | None:
    if not isinstance(doc, dict):
        return None
    src = doc.get("source")
    if isinstance(src, dict) and src.get("evidence") in ALL_EVIDENCE:
        return src["evidence"]
    std = doc.get("standard")
    if isinstance(std, dict) and std.get("evidence") in ALL_EVIDENCE:
        return std["evidence"]
    ev = doc.get("evidence")
    return ev if ev in ALL_EVIDENCE else None


def is_executable(doc: dict, kind: str | None = None) -> bool:
    ev = get_evidence(doc)
    if ev not in EXECUTABLE_EVIDENCE:
        return False
    if kind == "rule" or (kind is None and "check" in doc):
        return doc.get("verification_status") in ("verified", "tested")
    return True


def validate_doc(doc: dict, kind: str) -> bool:
    schema_name = KIND_TO_SCHEMA.get(kind)
    if schema_name is None:
        raise SchemaError(f"unknown kind: {kind}")
    if kind == "rule":
        _require_known_op(doc)
    if kind == "rule-set":
        for r in doc.get("rules", []) or []:
            _require_known_op(r)
    validator = Draft202012Validator(load_schema(schema_name))
    errors = sorted(validator.iter_errors(doc), key=lambda e: list(e.path))
    if errors:
        first = errors[0]
        loc = "/".join(map(str, first.path)) or "<root>"
        raise SchemaError(f"{loc}: {first.message}")
    # Evidence gate: knowledge artifacts must carry provenance.
    if kind in KNOWLEDGE_KINDS and get_evidence(doc) is None:
        raise SchemaError("missing provenance: no source.evidence / standard.evidence")
    return True


def _require_known_op(rule: dict) -> None:
    from .checks import OP_REGISTRY

    op = ((rule.get("check") or {}).get("op"))
    if op not in OP_REGISTRY:
        raise SchemaError(f"rule {rule.get('id')}: unknown check.op '{op}'")


# --------------------------------------------------------------------------- io

def load_file(path: str | Path):
    path = Path(path)
    with open(path, encoding="utf-8") as f:
        if path.suffix == ".json":
            return json.load(f)
        return yaml.safe_load(f)


def iter_files(paths) -> list[Path]:
    out: list[Path] = []
    for p in paths:
        p = Path(p)
        if p.is_dir():
            # `parts/catalog.json` is the provenance-tagged part dataset
            # validated by hwagent.parts, not a knowledge artifact. Skip only
            # that exact top-level path; other nested `parts/` dirs are real
            # knowledge artifacts and must stay in the evidence gate.
            for pattern in ("*.yaml", "*.yml", "*.json"):
                out.extend(f for f in sorted(p.rglob(pattern))
                           if f.relative_to(p).as_posix() != "parts/catalog.json")
        elif p.suffix in (".yaml", ".yml", ".json") and p.exists():
            out.append(p)
    # de-dup preserving order
    seen, uniq = set(), []
    for f in out:
        if f not in seen:
            seen.add(f)
            uniq.append(f)
    return uniq


def validate_paths(paths, kind_filter: str | None = None) -> list[dict]:
    results: list[dict] = []
    for f in iter_files(paths):
        try:
            doc = load_file(f)
            if doc is None:
                continue
            kind = detect_kind(doc, f)
            if kind_filter and kind != kind_filter:
                continue
            validate_doc(doc, kind)
            results.append({
                "path": str(f),
                "kind": kind,
                "valid": True,
                "executable": is_executable(doc, kind),
                "evidence": get_evidence(doc),
                "errors": [],
            })
        except SchemaError as e:
            results.append({"path": str(f), "kind": None, "valid": False,
                            "executable": False, "evidence": None, "errors": [str(e)]})
        except Exception as e:  # noqa: BLE001 - report, don't crash the batch
            results.append({"path": str(f), "kind": None, "valid": False,
                            "executable": False, "evidence": None,
                            "errors": [f"{type(e).__name__}: {e}"]})
    return results


def load_rules(paths) -> list[dict]:
    rules: list[dict] = []
    for f in iter_files(paths):
        doc = load_file(f)
        if doc is None:
            continue
        kind = detect_kind(doc, f)
        if kind == "rule":
            validate_doc(doc, "rule")
            rules.append(doc)
        elif kind == "rule-set":
            validate_doc(doc, "rule-set")
            for r in doc.get("rules", []) or []:
                validate_doc(r, "rule")
                rules.append(r)
    # stable order by id
    return sorted(rules, key=lambda r: r.get("id", ""))


def executable_rules(rules: list[dict]) -> list[dict]:
    return [r for r in rules if is_executable(r, "rule")]
