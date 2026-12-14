"""Project workspace layout (design §4.2, offline sections)."""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import yaml

from .errors import UsageError
from .fsutil import atomic_write_text

DIRS = ("checkpoints", "proposals", "bom", "reviews", "firmware")
FILES = {
    "requirements": "requirements.yaml",
    "board": "board.yaml",
    "constraints": "constraints.yaml",
    "netlist": "netlist.json",
    "parts_cache": "parts_cache.json",
    "verify": "verify.json",
    "report": "report.html",
    "project": "project.eprj3",
    "silicon": "silicon.yaml",
    "firmware_spec": "firmware-spec.json",
    "migration": "migration.json",
    "ess": "ess.json",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Project:
    root: Path

    @property
    def name(self) -> str:
        return json.loads((self.root / "project.json").read_text(encoding="utf-8"))["name"]

    @classmethod
    def create(cls, root: str | Path, name: str, prompt: str) -> "Project":
        root = Path(root)
        if root.exists() and any(root.iterdir()):
            raise UsageError(f"{root} 已存在且非空")
        root.mkdir(parents=True, exist_ok=True)
        for d in DIRS:
            (root / d).mkdir(exist_ok=True)
        meta = {"schema_version": 1, "name": name, "prompt": prompt, "created_at": _now()}
        atomic_write_text(root / "project.json",
                          json.dumps(meta, ensure_ascii=False, indent=2))
        return cls(root)

    @classmethod
    def load(cls, root: str | Path) -> "Project":
        root = Path(root)
        if not (root / "project.json").exists():
            raise UsageError(f"{root} 不是 hwagent 工程（缺 project.json）")
        return cls(root)

    def path(self, key: str) -> Path:
        # Known keys map to their layout names; anything else is a relative path.
        return self.root / FILES.get(key, key)

    def write_doc(self, key: str, doc: dict) -> Path:
        p = self.path(key)
        atomic_write_text(p, yaml.safe_dump(doc, allow_unicode=True, sort_keys=False))
        return p

    def read_doc(self, key: str) -> dict:
        p = self.path(key)
        if not p.exists():
            raise UsageError(f"缺少 {p}")
        doc = yaml.safe_load(p.read_text(encoding="utf-8"))
        if not isinstance(doc, dict):
            raise UsageError(f"{p} 不是映射")
        return doc

    def write_json(self, key: str, obj) -> Path:
        p = self.path(key)
        atomic_write_text(p, json.dumps(obj, ensure_ascii=False, indent=2))
        return p

    def read_json(self, key: str):
        p = self.path(key)
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    def status(self) -> dict:
        locked = 0
        if self.path("constraints").exists():
            doc = self.read_doc("constraints")
            locked = sum(1 for c in doc.get("constraints", []) if c.get("locked"))
        board = self.read_doc("board") if self.path("board").exists() else {}
        return {
            "root": str(self.root),
            "name": self.name,
            "has_requirements": self.path("requirements").exists(),
            "has_board": self.path("board").exists(),
            "has_constraints": self.path("constraints").exists(),
            "has_netlist": self.path("netlist").exists(),
            "has_verify": self.path("verify").exists(),
            "locked_constraints": locked,
            "instances": len((board or {}).get("instances", {}) or {}),
            "nets": len((board or {}).get("nets", {}) or {}),
        }
