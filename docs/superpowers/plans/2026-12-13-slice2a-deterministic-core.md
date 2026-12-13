# Hardware Main Pipeline · Slice 2A (Deterministic Core) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement the deterministic planning → board-model → parts → netlist → constraint-ledger → safety → verify → report → CLI path for hardware cases ①②③, with LLM only producing validated proposals and a fully offline fallback.

**Architecture:** A flat `hwagent` package gains `planner/`, `circuits/`, `parts/`, `verify/`, `report/`, plus `project.py`, `pipeline.py`, `netlist.py`, `safety.py`, `revise.py`. Every number and part reference comes from deterministic code or a provenance-tagged catalog; the LLM planner is an optional proposal source that is schema-validated and never writes state directly. This slice stops before `.eprj3` writing; Slice 2B drives the EasyEDA CLI for schematic/PCB/ERC/DRC/export.

**Tech Stack:** Python 3.10+, PyYAML, jsonschema, pytest; optional `httpx` for the LLM client, optional `rich` for tables.

## Global Constraints

- Python `>=3.10`; mandatory deps stay `pyyaml>=6`, `jsonschema>=4`; optional deps `rich>=13`, `jieba>=0.42`, `pypdf>=3`, `httpx>=0.24`. No new mandatory dependency.
- License discipline (design §11.1): only MIT/BSD/Apache content may be embedded; no GPL/AGPL code or data.
- Evidence gate: a rule or constraint is executable only when `evidence ∈ {datasheet-backed, application-note-backed, verified-by-build}` **and** (`verification_status ∈ {verified, tested}` for rules).
- LLM output is a proposal only: validate against JSON Schema **and** validate every LCSC id against the catalog **before** any file is written. On validation failure ≥2 times, fall back to the deterministic planner and record the fallback event.
- Never fabricate an LCSC id, pin number, or price. Catalog entries carry `source`, `verified_at`, `price_source` (`verified` | `estimate` | `unavailable`); reports must surface `estimate`/`unavailable`.
- Exit codes: `0` pass, `1` domain failure (schema/evidence/verify failure), `2` usage/IO/parse error, `3` §9 command not implemented in this slice. Every command supports `--json` with stable fields and `ensure_ascii=False`.
- All user-facing output is Chinese; `README.md` must contain `#嘉立创EDA AI生态热身赛`.
- No network in unit tests. EDA-dependent tests skip when `lceda-pro` is absent.
- Writes are atomic; any mutation after project creation is preceded by a checkpoint; failures must be visible in `verify.json` and `report.html`, never hidden.
- This slice must not claim ERC/DRC/DFM/Gerber pass. `verify` reports those as `unverified` until Slice 2B runs the editor.

---

## File Structure

| Path | Responsibility |
|---|---|
| `hwagent/fsutil.py` | atomic file writes + SHA-256 tree hashing |
| `hwagent/config.py` | `~/.config/hwagent/config.yaml` + env overrides |
| `hwagent/project.py` | project workspace layout, load/create/status |
| `hwagent/planner/schema.py` | requirements + design JSON Schema |
| `hwagent/planner/rules_fallback.py` | deterministic prompt → requirements spec |
| `hwagent/planner/llm.py` | OpenAI-compatible proposal client + L2 validation |
| `hwagent/planner/plan.py` | planner orchestration + degradation audit |
| `hwagent/circuits/base.py` | `PartReq`, `CircuitDesign`, template registry |
| `hwagent/circuits/ne555.py` | 555 breathing-LED topology |
| `hwagent/circuits/ch340n.py` | CH340N USB-UART topology |
| `hwagent/parts/catalog.py` | catalog load/search/validate |
| `hwagent/parts/selector.py` | deterministic selection + scoring/alternatives |
| `hwagent/parts/live.py` | live `lib_query` refresh protocol + cache |
| `hwagent/netlist.py` | board-model/netlist build + consistency + Protel export |
| `hwagent/ledger.py` | ledger build + locked-constraint conflict detection (extend) |
| `hwagent/safety.py` | checkpoints, atomic transaction, restore, manifest |
| `hwagent/verify/loop.py` | ≤3-round verify loop + metrics |
| `hwagent/verify/repairs.py` | deterministic repair strategies |
| `hwagent/report/html.py` | self-contained HTML review package |
| `hwagent/pipeline.py` | `new` orchestration |
| `hwagent/revise.py` | supported incremental revisions for case ② |
| `hwagent/cli.py` | wire commands + exit codes/JSON |
| `hwagent/schema/spec.json` | unchanged (9-class spec gate stays compatible) |
| `hardware-knowledge/parts/catalog.json` | provenance-tagged part catalog |
| `tests/...` | one test module per unit |

---

### Task 1: Filesystem helpers, config, project workspace

**Files:**
- Create: `hwagent/fsutil.py`
- Create: `hwagent/config.py`
- Create: `hwagent/project.py`
- Test: `tests/test_project.py`

**Interfaces:**
- Consumes: `hwagent.errors.UsageError`
- Produces: `atomic_write_text(path, text) -> None`; `sha256_file(path) -> str`; `tree_hashes(root, exclude=()) -> dict[str, str]`; `Config`; `load_config(path=None) -> Config`; `Project.create(root, name, prompt) -> Project`; `Project.load(root) -> Project`; `Project.write_doc(key, doc) -> Path`; `Project.read_doc(key) -> dict`; `Project.write_json(key, obj) -> Path`; `Project.read_json(key) -> dict|None`; `Project.status() -> dict`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_project.py
import json
from pathlib import Path

import pytest
import yaml

from hwagent.config import Config, load_config
from hwagent.errors import UsageError
from hwagent.fsutil import atomic_write_text, tree_hashes
from hwagent.project import Project


def test_create_and_load_project(tmp_path):
    p = Project.create(tmp_path / "p1", "blink1", "555 呼吸灯")
    assert (p.root / "project.json").exists()
    assert (p.root / "checkpoints").is_dir()
    assert Project.load(p.root).name == "blink1"
    p.write_doc("board", {"kind": "board-model", "board": {"name": "blink1"}})
    assert p.read_doc("board")["board"]["name"] == "blink1"


def test_create_refuses_nonempty_dir(tmp_path):
    root = tmp_path / "p1"
    root.mkdir()
    (root / "x").write_text("x")
    with pytest.raises(UsageError):
        Project.create(root, "x", "p")


def test_status_reports_missing_sections(tmp_path):
    p = Project.create(tmp_path / "p1", "x", "p")
    s = p.status()
    assert s["has_requirements"] is False
    assert s["has_board"] is False
    assert s["locked_constraints"] == 0


def test_atomic_write_replaces(tmp_path):
    f = tmp_path / "a.txt"
    atomic_write_text(f, "one")
    atomic_write_text(f, "two")
    assert f.read_text() == "two"
    assert not list(tmp_path.glob(".a.txt.*"))


def test_tree_hashes_excludes(tmp_path):
    (tmp_path / "a").write_text("a")
    (tmp_path / "skip").mkdir()
    (tmp_path / "skip" / "b").write_text("b")
    h = tree_hashes(tmp_path, exclude=("skip",))
    assert "a" in h and "skip/b" not in h


def test_config_env_override(monkeypatch, tmp_path):
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text(yaml.safe_dump({"llm": {"base_url": "http://x", "model": "m1"}}))
    monkeypatch.setenv("HWAGENT_LLM_API_KEY", "k")
    cfg = load_config(cfg_file)
    assert isinstance(cfg, Config)
    assert cfg.llm_enabled is True
    assert cfg.model == "m1"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_project.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'hwagent.fsutil'`

- [ ] **Step 3: Implement the helpers**

```python
# hwagent/fsutil.py
"""Atomic file writes and tree hashing used by the safety layer."""
from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path


def atomic_write_bytes(path: str | Path, data: bytes) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
        raise


def atomic_write_text(path: str | Path, text: str, encoding: str = "utf-8") -> None:
    atomic_write_bytes(path, text.encode(encoding))


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def tree_hashes(root: str | Path, exclude: tuple[str, ...] = ()) -> dict[str, str]:
    root = Path(root)
    out: dict[str, str] = {}
    for f in sorted(root.rglob("*")):
        if not f.is_file():
            continue
        rel = f.relative_to(root).as_posix()
        if any(rel == e or rel.startswith(e.rstrip("/") + "/") for e in exclude):
            continue
        out[rel] = sha256_file(f)
    return out
```

```python
# hwagent/config.py
"""Global config: ~/.config/hwagent/config.yaml plus env overrides."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import yaml

DEFAULT_CONFIG_PATH = Path.home() / ".config" / "hwagent" / "config.yaml"


@dataclass(frozen=True)
class Config:
    base_url: str | None = None
    api_key: str | None = None
    model: str = "deepseek-chat"
    rules_dir: str = "hardware-knowledge/interfaces"
    parts_catalog: str = "hardware-knowledge/parts/catalog.json"

    @property
    def llm_enabled(self) -> bool:
        return bool(self.base_url and self.api_key)


def load_config(path: str | Path | None = None) -> Config:
    path = Path(path) if path else DEFAULT_CONFIG_PATH
    doc: dict = {}
    if path.exists():
        loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            doc = loaded
    llm = doc.get("llm") or {}
    env = os.environ
    return Config(
        base_url=env.get("HWAGENT_LLM_BASE_URL") or llm.get("base_url"),
        api_key=env.get("HWAGENT_LLM_API_KEY") or llm.get("api_key"),
        model=env.get("HWAGENT_LLM_MODEL") or llm.get("model") or "deepseek-chat",
        rules_dir=doc.get("rules_dir", "hardware-knowledge/interfaces"),
        parts_catalog=doc.get("parts_catalog", "hardware-knowledge/parts/catalog.json"),
    )
```

```python
# hwagent/project.py
"""Project workspace layout (design §4.2, offline sections)."""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import yaml

from .errors import UsageError
from .fsutil import atomic_write_text

DIRS = ("checkpoints", "proposals", "bom", "reviews")
FILES = {
    "requirements": "requirements.yaml",
    "board": "board.yaml",
    "constraints": "constraints.yaml",
    "netlist": "netlist.json",
    "parts_cache": "parts_cache.json",
    "verify": "verify.json",
    "report": "report.html",
    "project": "project.eprj3",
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_project.py -v`
Expected: 6 passed

- [ ] **Step 5: Commit**

```bash
git add hwagent/fsutil.py hwagent/config.py hwagent/project.py tests/test_project.py
git commit -m "feat(project): atomic fs helpers, config, project workspace"
```

---

### Task 2: Requirements schema + deterministic planner

**Files:**
- Modify: `hwagent/errors.py` (add `UnsupportedRequest`)
- Create: `hwagent/planner/__init__.py`
- Create: `hwagent/planner/schema.py`
- Create: `hwagent/planner/rules_fallback.py`
- Test: `tests/test_planner_fallback.py`

**Interfaces:**
- Consumes: `hwagent.errors.SchemaError`, `hwagent.errors.UnsupportedRequest`
- Produces: `validate_requirements(doc) -> None`; `plan(prompt) -> dict` returning a doc `{schema_version, kind: "spec", spec, design, assumptions, provenance}`; `SUPPORTED_CIRCUITS`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_planner_fallback.py
import pytest

from hwagent.errors import SchemaError, UnsupportedRequest
from hwagent.planner.rules_fallback import plan
from hwagent.planner.schema import validate_requirements


def test_555_prompt_extracts_constraints():
    doc = plan("设计一个5V USB供电的555 LED呼吸灯，成本不超过10元，板子不大于30x20mm")
    validate_requirements(doc)
    assert doc["design"]["circuit"] == "ne555_blinker_v1"
    assert doc["spec"]["dimensions"]["max_mm"] == [30, 20]
    assert doc["spec"]["cost"]["cny_max"] == 10
    assert doc["spec"]["input"]["vin_nominal_v"] == 5.0
    assert doc["provenance"]["planner"] == "rules_fallback"


def test_555_period_parameter():
    doc = plan("555 呼吸灯，呼吸周期 3 秒，5V 供电")
    validate_requirements(doc)
    assert doc["design"]["params"]["period_s"] == 3.0


def test_ch340n_prompt_selected():
    doc = plan("USB Type-C转串口模块，用CH340N，带电源指示灯和TX/RX指示灯")
    validate_requirements(doc)
    assert doc["design"]["circuit"] == "ch340n_usb_uart_v1"
    assert {i["kind"] for i in doc["spec"]["interfaces"]} == {"usb", "uart"}


def test_defaults_recorded_as_assumptions():
    doc = plan("555 呼吸灯")
    texts = " ".join(a["text"] for a in doc["assumptions"])
    assert "30x20" in texts or "30×20" in texts
    assert "10" in texts


def test_unknown_prompt_rejected():
    with pytest.raises(UnsupportedRequest) as e:
        plan("设计一块 220V 交流电机驱动板")
    assert "ne555_blinker_v1" in str(e.value)
    assert "ch340n_usb_uart_v1" in str(e.value)


def test_schema_rejects_missing_field():
    with pytest.raises(SchemaError):
        validate_requirements({"kind": "spec", "spec": {}, "design": {"circuit": "ne555_blinker_v1"}})
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_planner_fallback.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'hwagent.planner'`

- [ ] **Step 3: Implement schema and fallback planner**

```python
# hwagent/errors.py  (append these classes after UsageError)
class UnsupportedRequest(HwagentError):
    """A request outside the supported circuit/interface envelope -> exit 1."""


class DesignError(HwagentError):
    """The deterministic design build produced an invalid board -> exit 1."""


class VerifyError(HwagentError):
    """Verification failed -> exit 1."""
```

```python
# hwagent/planner/__init__.py
"""Requirements planning: deterministic fallback + optional LLM proposal."""
```

```python
# hwagent/planner/schema.py
"""JSON Schema for requirements + design intent (design §5.13 L1)."""
from __future__ import annotations

from jsonschema import Draft202012Validator

from ..errors import SchemaError

SUPPORTED_CIRCUITS = ("ne555_blinker_v1", "ch340n_usb_uart_v1")

REQUIRED_SPEC_FIELDS = (
    "input", "loads", "interfaces", "environment", "dimensions",
    "cost", "certification", "mounting", "lifecycle",
)

DESIGN_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "required": ["circuit"],
    "properties": {
        "circuit": {"type": "string", "enum": list(SUPPORTED_CIRCUITS)},
        "params": {
            "type": "object",
            "properties": {
                "period_s": {"type": "number", "exclusiveMinimum": 0},
                "led_color": {"type": "string"},
                "indicators": {"type": "array", "items": {"type": "string"}},
            },
            "additionalProperties": True,
        },
    },
    "additionalProperties": False,
}

REQUIREMENTS_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "required": ["schema_version", "kind", "spec", "design"],
    "properties": {
        "schema_version": {"type": "integer"},
        "kind": {"const": "spec"},
        "spec": {
            "type": "object",
            "required": list(REQUIRED_SPEC_FIELDS),
            "properties": {
                "input": {"type": "object"},
                "loads": {"type": "array", "minItems": 1},
                "interfaces": {"type": "array", "minItems": 1},
                "environment": {"type": "object"},
                "dimensions": {
                    "type": "object",
                    "required": ["max_mm"],
                    "properties": {
                        "max_mm": {"type": "array", "items": {"type": "number"},
                                   "minItems": 2, "maxItems": 2},
                        "layers": {"type": "integer", "minimum": 1},
                    },
                    "additionalProperties": True,
                },
                "cost": {
                    "type": "object",
                    "required": ["cny_max"],
                    "properties": {"cny_max": {"type": "number", "exclusiveMinimum": 0}},
                    "additionalProperties": True,
                },
                "certification": {"type": "array"},
                "mounting": {"type": "object"},
                "lifecycle": {"type": "object"},
            },
            "additionalProperties": True,
        },
        "design": DESIGN_SCHEMA,
        "assumptions": {"type": "array"},
        "provenance": {"type": "object"},
    },
    "additionalProperties": True,
}

_VALIDATOR = Draft202012Validator(REQUIREMENTS_SCHEMA)


def validate_requirements(doc: dict) -> None:
    errors = sorted(_VALIDATOR.iter_errors(doc), key=lambda e: list(e.path))
    if errors:
        first = errors[0]
        loc = "/".join(map(str, first.path)) or "<root>"
        raise SchemaError(f"{loc}: {first.message}")
```

```python
# hwagent/planner/rules_fallback.py
"""Deterministic prompt -> requirements spec for the supported circuits.

No network, no model. Every default becomes an explicit assumption.
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone

from ..errors import UnsupportedRequest
from .schema import SUPPORTED_CIRCUITS


def _num(pattern: str, text: str, default=None, cast=float):
    m = re.search(pattern, text, re.I)
    return cast(m.group(1)) if m else default


def _dims(text: str, default: tuple[int, int]) -> tuple[int, int, bool]:
    m = re.search(r"(\d+(?:\.\d+)?)\s*[x×*]\s*(\d+(?:\.\d+)?)\s*mm", text, re.I)
    if m:
        return int(float(m.group(1))), int(float(m.group(2))), False
    return default[0], default[1], True


def _cost(text: str, default: float) -> tuple[float, bool]:
    m = re.search(r"(?:成本|价格|预算)?[^0-9]{0,8}(\d+(?:\.\d+)?)\s*(?:元|块)", text)
    if m:
        return float(m.group(1)), False
    return default, True


def _period(text: str, default: float) -> float:
    return _num(r"(\d+(?:\.\d+)?)\s*(?:秒|s)\s*(?:一个|的)?\s*(?:呼吸|周期)", text,
                default=default, cast=float)


def _assumption(aid: str, text: str, impact: str) -> dict:
    return {"id": aid, "text": text, "impact": impact, "needs_user": True}


def _common(prompt: str, dims: tuple[int, int], cost: float):
    w, h, d_default = _dims(prompt, dims)
    c, c_default = _cost(prompt, cost)
    assumptions = []
    if d_default:
        assumptions.append(_assumption(
            f"A{len(assumptions)+1}", f"未给出板框尺寸，默认 {w}x{h}mm",
            "板框大小影响布局与成本；可在 revise 中修改，但锁定后需解锁"))
    if c_default:
        assumptions.append(_assumption(
            f"A{len(assumptions)+1}", f"未给出成本上限，默认 {c:.0f} 元",
            "成本上限用于 BOM 门槛；价格字段为估算值时会在报告中标注"))
    assumptions.append(_assumption(
        f"A{len(assumptions)+1}", "未指定工作温度，按 0..40°C 室内原型评估",
        "环境温度影响器件等级选择；本切片不选工业级料"))
    return w, h, c, assumptions


def _plan_555(prompt: str) -> dict:
    w, h, c, assumptions = _common(prompt, (30, 20), 10.0)
    period = _period(prompt, 2.0)
    assumptions.append(_assumption(
        f"A{len(assumptions)+1}",
        f"呼吸周期按 {period:g}s 设计（RA=100k, RB=1.5M, CT=1uF 的 E24 近似）",
        "周期由 555 无稳态公式计算，偏差 >10% 时规则检查会报错"))
    return {
        "schema_version": 1,
        "kind": "spec",
        "spec": {
            "input": {"vin_nominal_v": 5.0, "source": "USB", "range": "4.75-5.25V"},
            "loads": [{"name": "LED_BREATH", "rail": "+5V", "current_ma": 20}],
            "interfaces": [{"kind": "usb", "connector": "USB-C", "role": "sink"}],
            "environment": {"temp_c": "0..40", "indoor": True},
            "dimensions": {"max_mm": [w, h], "layers": 2},
            "cost": {"cny_max": c},
            "certification": [],
            "mounting": {"holes": []},
            "lifecycle": {"target": "prototype", "years": 2},
        },
        "design": {"circuit": "ne555_blinker_v1",
                   "params": {"period_s": period, "led_color": "red"}},
        "assumptions": assumptions,
        "provenance": {"planner": "rules_fallback", "confidence": "deterministic",
                       "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
                       "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")},
    }


def _plan_ch340n(prompt: str) -> dict:
    w, h, c, assumptions = _common(prompt, (40, 25), 15.0)
    assumptions.append(_assumption(
        f"A{len(assumptions)+1}", "UART 电平按 5V TTL 设计（CH340N 由 USB 5V 供电）",
        "若目标 MCU 为 3.3V，需要串联电阻或电平转换；interface-check 会按 level_pairs 检查"))
    indicators = []
    if "电源" in prompt or "PWR" in prompt.upper():
        indicators.append("power")
    if "TX" in prompt.upper() or "TX/RX" in prompt.upper():
        indicators.extend(["tx", "rx"])
    return {
        "schema_version": 1,
        "kind": "spec",
        "spec": {
            "input": {"vin_nominal_v": 5.0, "source": "USB", "range": "4.75-5.25V"},
            "loads": [
                {"name": "UART_BRIDGE", "rail": "+5V", "current_ma": 12},
                {"name": "INDICATORS", "rail": "+5V", "current_ma": 4},
            ],
            "interfaces": [
                {"kind": "usb", "connector": "USB-C", "role": "device"},
                {"kind": "uart", "connector": "1x4-2.54", "logic_v": 5.0},
            ],
            "environment": {"temp_c": "0..40", "indoor": True},
            "dimensions": {"max_mm": [w, h], "layers": 2},
            "cost": {"cny_max": c},
            "certification": [],
            "mounting": {"holes": []},
            "lifecycle": {"target": "prototype", "years": 2},
        },
        "design": {"circuit": "ch340n_usb_uart_v1",
                   "params": {"indicators": indicators or ["power", "tx", "rx"]}},
        "assumptions": assumptions,
        "provenance": {"planner": "rules_fallback", "confidence": "deterministic",
                       "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
                       "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")},
    }


def plan(prompt: str) -> dict:
    text = prompt.lower()
    if "555" in text or "呼吸灯" in text:
        return _plan_555(prompt)
    if "ch340" in text or "转串口" in text or "usb 转串口" in text:
        return _plan_ch340n(prompt)
    raise UnsupportedRequest(
        "不支持的需求：当前可确定性生成 "
        + " / ".join(SUPPORTED_CIRCUITS)
        + "。可替代路径：把需求改写为 555 呼吸灯或 CH340N USB 转串口，"
          "或在 Slice 2B 后用模板扩展。"
    )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_planner_fallback.py -v`
Expected: 6 passed

- [ ] **Step 5: Commit**

```bash
git add hwagent/errors.py hwagent/planner tests/test_planner_fallback.py
git commit -m "feat(planner): requirements schema + deterministic fallback for 555/CH340N"
```

---

### Task 3: LLM proposal client + degradation audit

**Files:**
- Create: `hwagent/planner/llm.py`
- Create: `hwagent/planner/plan.py`
- Test: `tests/test_planner_llm.py`

**Interfaces:**
- Consumes: `Config`, `validate_requirements`, `rules_fallback.plan`, `hwagent.errors.UnsupportedRequest`
- Produces: `llm.propose(prompt, cfg, catalog_lcsc=None, rules=None) -> dict`; `llm.PlannerUnavailable`; `plan.plan(prompt, cfg, catalog_lcsc=None, rules=None) -> PlanOutcome`; `PlanOutcome.doc`, `.source` (`"llm"` | `"rules_fallback"`), `.audit: list[dict]`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_planner_llm.py
import json

import pytest

from hwagent.config import Config
from hwagent.planner import llm
from hwagent.planner import plan as plan_mod


VALID = {
    "schema_version": 1,
    "kind": "spec",
    "spec": {
        "input": {"vin_nominal_v": 5.0},
        "loads": [{"name": "LED", "current_ma": 20}],
        "interfaces": [{"kind": "usb", "connector": "USB-C"}],
        "environment": {"temp_c": "0..40"},
        "dimensions": {"max_mm": [30, 20], "layers": 2},
        "cost": {"cny_max": 10},
        "certification": [],
        "mounting": {},
        "lifecycle": {"target": "prototype"},
    },
    "design": {"circuit": "ne555_blinker_v1", "params": {"period_s": 2.0}},
}


def test_llm_accepts_valid_proposal(monkeypatch):
    cfg = Config(base_url="http://x", api_key="k")
    monkeypatch.setattr(llm, "_post_json", lambda *a, **k: ValidResponse(VALID))
    doc = llm.propose("555 呼吸灯", cfg)
    assert doc["design"]["circuit"] == "ne555_blinker_v1"


class ValidResponse(dict):
    pass


def test_llm_retries_then_fails(monkeypatch):
    cfg = Config(base_url="http://x", api_key="k")
    bad = dict(VALID, design={"circuit": "not_a_circuit"})
    calls = {"n": 0}

    def fake(*a, **k):
        calls["n"] += 1
        return bad

    monkeypatch.setattr(llm, "_post_json", fake)
    with pytest.raises(llm.PlannerUnavailable):
        llm.propose("x", cfg)
    assert calls["n"] == 2


def test_llm_rejects_unverified_lcsc(monkeypatch):
    cfg = Config(base_url="http://x", api_key="k")
    bad = dict(VALID, parts=[{"lcsc": "C999999"}])
    monkeypatch.setattr(llm, "_post_json", lambda *a, **k: bad)
    with pytest.raises(llm.PlannerUnavailable):
        llm.propose("x", cfg, catalog_lcsc={"C7707"})


def test_orchestrator_falls_back(monkeypatch):
    cfg = Config(base_url="http://x", api_key="k")
    monkeypatch.setattr(llm, "_post_json", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("down")))
    outcome = plan_mod.plan("555 呼吸灯", cfg)
    assert outcome.source == "rules_fallback"
    assert outcome.audit[-1]["event"] == "rules_fallback"
    assert outcome.doc["design"]["circuit"] == "ne555_blinker_v1"


def test_orchestrator_uses_llm(monkeypatch):
    cfg = Config(base_url="http://x", api_key="k")
    monkeypatch.setattr(llm, "_post_json", lambda *a, **k: VALID)
    outcome = plan_mod.plan("555 呼吸灯", cfg)
    assert outcome.source == "llm"
    assert outcome.audit[0]["event"] == "llm_accepted"


def test_no_key_uses_fallback():
    outcome = plan_mod.plan("555 呼吸灯", Config())
    assert outcome.source == "rules_fallback"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_planner_llm.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'hwagent.planner.llm'`

- [ ] **Step 3: Implement the client and orchestrator**

```python
# hwagent/planner/llm.py
"""Optional OpenAI-compatible planner. Output is a proposal, never state."""
from __future__ import annotations

import json
import urllib.error
import urllib.request

from ..config import Config
from ..errors import HwagentError
from .schema import validate_requirements

SYSTEM_PROMPT = """你是硬件需求规划器。只输出 JSON，不输出解释、代码或 Markdown。
必须满足：
1. 输出一个 requirements 文档，包含 9 类 spec 字段、design.circuit（只能是 ne555_blinker_v1 或 ch340n_usb_uart_v1）。
2. 不知道的值写入 assumptions（id/text/impact/needs_user），不要编造。
3. 不得输出任何 LCSC 料号；选型由确定性代码完成。
4. 数值必须可由确定性公式复核；无法复核的数值不要输出。
"""


class PlannerUnavailable(HwagentError):
    """LLM proposal could not be validated; caller must fall back."""


def _post_json(cfg: Config, payload: dict, timeout: float = 60.0) -> dict:
    url = cfg.base_url.rstrip("/") + "/chat/completions"
    body = json.dumps(payload).encode()
    req = urllib.request.Request(
        url, data=body,
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {cfg.api_key}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode())
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
        raise RuntimeError(f"LLM request failed: {e}") from e
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as e:
        raise RuntimeError(f"LLM response shape invalid: {e}") from e
    return json.loads(content) if isinstance(content, str) else content


def _lcsc_refs(doc) -> list[str]:
    found: list[str] = []

    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k == "lcsc" and isinstance(v, str):
                    found.append(v)
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(doc)
    return found


def _enforce_supply_envelope(doc: dict) -> None:
    inp = ((doc.get("spec") or {}).get("input") or {})
    vin = inp.get("vin_nominal_v")
    source = str(inp.get("source", "")).lower()
    if vin is None or not (4.75 <= float(vin) <= 5.25):
        raise ValueError(f"不支持的供电电压: {vin} (仅 5V USB)")
    if "usb" not in source:
        raise ValueError(f"不支持的供电来源: {source} (仅 USB)")


def propose(prompt: str, cfg: Config, catalog_lcsc=None, rules=None) -> dict:
    known = sorted(catalog_lcsc or [])
    rule_ids = [r.get("id") for r in (rules or []) if r.get("id")]
    user = json.dumps({
        "prompt": prompt,
        "allowed_circuits": ["ne555_blinker_v1", "ch340n_usb_uart_v1"],
        "known_rule_ids": rule_ids,
        "known_lcsc": known,
    }, ensure_ascii=False)
    payload = {
        "model": cfg.model,
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                     {"role": "user", "content": user}],
    }
    errors: list[str] = []
    for _ in range(2):
        try:
            doc = _post_json(cfg, payload)
            validate_requirements(doc)
            _enforce_supply_envelope(doc)
            for lcsc in _lcsc_refs(doc):
                if catalog_lcsc is not None and lcsc not in catalog_lcsc:
                    raise ValueError(f"未核验的 LCSC 料号: {lcsc}")
            return doc
        except Exception as e:  # noqa: BLE001 - collect and retry
            errors.append(str(e))
    raise PlannerUnavailable("LLM 提案未通过校验: " + " | ".join(errors[-2:]))
```

```python
# hwagent/planner/plan.py
"""Planner orchestration: LLM proposal first, deterministic fallback always."""
from __future__ import annotations

from dataclasses import dataclass, field

from ..config import Config
from . import llm, rules_fallback
from .schema import validate_requirements


@dataclass
class PlanOutcome:
    doc: dict
    source: str
    audit: list[dict] = field(default_factory=list)


def plan(prompt: str, cfg: Config, catalog_lcsc=None, rules=None) -> PlanOutcome:
    audit: list[dict] = []
    if cfg.llm_enabled:
        try:
            doc = llm.propose(prompt, cfg, catalog_lcsc=catalog_lcsc, rules=rules)
            audit.append({"event": "llm_accepted", "model": cfg.model})
            return PlanOutcome(doc=doc, source="llm", audit=audit)
        except Exception as e:  # noqa: BLE001 - degrade, never fabricate
            audit.append({"event": "llm_failed", "model": cfg.model,
                          "error": str(e)[:300]})
    doc = rules_fallback.plan(prompt)
    validate_requirements(doc)
    audit.append({"event": "rules_fallback"})
    return PlanOutcome(doc=doc, source="rules_fallback", audit=audit)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_planner_llm.py -v`
Expected: 6 passed

- [ ] **Step 5: Commit**

```bash
git add hwagent/planner/llm.py hwagent/planner/plan.py tests/test_planner_llm.py
git commit -m "feat(planner): validated LLM proposal client with deterministic fallback"
```

---

### Task 4: Circuit template framework + NE555 breathing-LED circuit

**Files:**
- Create: `hwagent/circuits/__init__.py`
- Create: `hwagent/circuits/base.py`
- Create: `hwagent/circuits/ne555.py`
- Test: `tests/test_circuit_ne555.py`

**Interfaces:**
- Consumes: `hwagent.tools.calc`
- Produces: `PartReq`, `CircuitDesign`, `build(name, spec_doc) -> CircuitDesign`; `TEMPLATES: dict[str, callable]`; `choose_timer(period_s) -> (ra_ohm, rb_ohm, ct_f)`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_circuit_ne555.py
from hwagent.circuits import build
from hwagent.circuits.ne555 import choose_timer
from hwagent.planner.rules_fallback import plan
from hwagent.tools import calc


def test_timer_choice_hits_two_seconds():
    ra, rb, ct = choose_timer(2.0)
    period = calc.astable_period(ra, rb, ct)
    assert abs(period - 2.0) / 2.0 < 0.15
    assert ra == 100_000


def test_555_design_shape():
    spec = plan("5V USB 555 呼吸灯，板子 30x20mm，成本 10 元")
    d = build("ne555_blinker_v1", spec)
    refs = {p.ref for p in d.parts}
    assert {"U1", "Q1", "J1", "D1"} <= refs
    assert "CAP" in d.nets and "LED_K" in d.nets
    assert len(d.nets["CAP"]) >= 5
    kinds = {p.get("kind") for p in d.peripherals}
    assert {"decoupling", "timing_rc", "led_drive"} <= kinds


def test_555_timer_net_has_no_bjt():
    spec = plan("555 呼吸灯")
    d = build("ne555_blinker_v1", spec)
    assert d.instances["Q1"]["kind"] == "mosfet"
    assert not any(d.instances[m.split(".")[0]]["kind"] == "bjt"
                   for m in d.nets["CAP"])
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_circuit_ne555.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'hwagent.circuits'`

- [ ] **Step 3: Implement the framework and 555 template**

```python
# hwagent/circuits/__init__.py
"""Deterministic circuit templates (no model, no free-form code)."""
from .base import CircuitDesign, PartReq, TEMPLATES
from .ne555 import build_ne555
from .ch340n import build_ch340n

TEMPLATES.update({
    "ne555_blinker_v1": build_ne555,
    "ch340n_usb_uart_v1": build_ch340n,
})


def build(name: str, spec_doc: dict) -> CircuitDesign:
    if name not in TEMPLATES:
        raise KeyError(f"unknown circuit template: {name}")
    return TEMPLATES[name](spec_doc)
```

```python
# hwagent/circuits/base.py
"""Shared dataclasses for circuit templates."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class PartReq:
    ref: str
    key: str
    kind: str
    value: str | None = None
    role: str | None = None


@dataclass
class CircuitDesign:
    template: str
    parts: list[PartReq]
    nets: dict[str, list[str]]
    peripherals: list[dict]
    supply: dict
    instances: dict[str, dict]
    assumptions: list[dict] = field(default_factory=list)
    params: dict = field(default_factory=dict)
    nc_pins: list[str] = field(default_factory=list)
    timer_nets: list[str] = field(default_factory=list)
    uart_links: list[dict] = field(default_factory=list)
    level_pairs: list[dict] = field(default_factory=list)


TEMPLATES: dict = {}


def snap_e24(value: float) -> float:
    """Snap a positive number to the nearest E24 value (1.0 .. 9.1)."""
    import math
    if value <= 0:
        raise ValueError("value must be positive")
    exp = math.floor(math.log10(value))
    base = 10 ** exp
    e24 = (1.0, 1.1, 1.2, 1.3, 1.5, 1.6, 1.8, 2.0, 2.2, 2.4, 2.7,
           3.0, 3.3, 3.6, 3.9, 4.3, 4.7, 5.1, 5.6, 6.2, 6.8, 7.5, 8.2, 9.1)
    mant = value / base
    best = min(e24, key=lambda x: abs(x - mant))
    return round(best * base, 4)
```

```python
# hwagent/circuits/ne555.py
"""555 astable breathing LED: triangle wave on CAP drives a MOSFET gate.

Topology is the verified one from docs/superpowers/specs/2026-12-10-555-breathing-led-design.md.
The timer node must not draw DC current; the MOSFET gate is the only load.
"""
from __future__ import annotations

import math

from ..tools import calc
from .base import CircuitDesign, PartReq, snap_e24


def choose_timer(period_s: float) -> tuple[float, float, float]:
    ra = 100_000.0
    for ct in (100e-9, 1e-6, 10e-6):
        rb = (period_s / (calc.LN2 * ct) - ra) / 2.0
        if 10_000 <= rb <= 10_000_000:
            return ra, snap_e24(rb), ct
    ct = 1e-6
    rb = (period_s / (calc.LN2 * ct) - ra) / 2.0
    return ra, snap_e24(rb), ct


def _fmt_ohm(v: float) -> str:
    if v >= 1e6:
        return f"{v/1e6:g}M"
    if v >= 1e3:
        return f"{v/1e3:g}k"
    return f"{v:g}"


def _fmt_cap(f: float) -> str:
    if f >= 1e-6:
        return f"{f/1e-6:g}uF"
    return f"{f/1e-9:g}nF"


def build_ne555(spec_doc: dict) -> CircuitDesign:
    params = (spec_doc.get("design") or {}).get("params") or {}
    period = float(params.get("period_s", 2.0))
    ra, rb, ct = choose_timer(period)
    c_cont = 100e-9
    c_dec = 100e-9
    c_bulk = 1e-6
    r_rs = 68.0
    r_led = 150.0
    r_cc = 5_100.0

    parts = [
        PartReq("U1", "tlc555_soic8", "ic", "TLC555QDRG4", "timer"),
        PartReq("Q1", "ao3400a_sot23", "mosfet", "AO3400A", "led_driver"),
        PartReq("J1", "usb_c_16p", "connector", "TYPE-C-31-M-12", "usb_sink"),
        PartReq("R1", "res_100k_0805", "resistor", _fmt_ohm(ra), "timer_ra"),
        PartReq("R2", "res_1m5_0805", "resistor", _fmt_ohm(rb), "timer_rb"),
        PartReq("R3", "res_68r_0805", "resistor", _fmt_ohm(r_rs), "source_feedback"),
        PartReq("R4", "res_150r_0805", "resistor", _fmt_ohm(r_led), "led_limit"),
        PartReq("R5", "res_5k1_0805", "resistor", _fmt_ohm(r_cc), "cc1_pulldown"),
        PartReq("R6", "res_5k1_0805", "resistor", _fmt_ohm(r_cc), "cc2_pulldown"),
        PartReq("C1", "cap_1uf_0805", "cap", _fmt_cap(ct), "timer_ct"),
        PartReq("C2", "cap_100nf_0805", "cap", _fmt_cap(c_cont), "cont_cap"),
        PartReq("C3", "cap_100nf_0805", "cap", _fmt_cap(c_dec), "decoupling"),
        PartReq("C4", "cap_1uf_0805", "cap", _fmt_cap(c_bulk), "bulk"),
        PartReq("D1", "led_red_0805", "led", "red", "breath_led"),
    ]

    nets = {
        "+5V": ["J1.A4B9", "J1.B4A9", "U1.8", "R1.1", "R4.1", "C3.2", "C4.2"],
        "GND": ["J1.A1B12", "J1.B1A12", "J1.1", "J1.2", "J1.3", "J1.4",
                "U1.1", "R5.2", "R6.2", "C1.1", "C2.1", "C3.1", "C4.1",
                "R3.2"],
        "CC1": ["J1.A5", "R5.1"],
        "CC2": ["J1.B5", "R6.1"],
        "DIS": ["U1.7", "R1.2", "R2.1"],
        "CAP": ["U1.2", "U1.6", "R2.2", "C1.2", "Q1.1"],
        "CONT": ["U1.5", "C2.2"],
        "Q1S": ["Q1.2", "R3.1"],
        "LED_K": ["Q1.3", "D1.2"],
        "D1A": ["D1.1", "R4.2"],
    }

    instances = {
        "U1": {"kind": "ic", "value": "TLC555QDRG4", "rail": "+5V",
               "current_ma": 3},
        "Q1": {"kind": "mosfet", "value": "AO3400A"},
        "J1": {"kind": "connector", "value": "TYPE-C-31-M-12"},
        "R1": {"kind": "resistor", "value": _fmt_ohm(ra), "value_ohm": ra},
        "R2": {"kind": "resistor", "value": _fmt_ohm(rb), "value_ohm": rb},
        "R3": {"kind": "resistor", "value": _fmt_ohm(r_rs), "value_ohm": r_rs},
        "R4": {"kind": "resistor", "value": _fmt_ohm(r_led), "value_ohm": r_led},
        "R5": {"kind": "resistor", "value": _fmt_ohm(r_cc), "value_ohm": r_cc},
        "R6": {"kind": "resistor", "value": _fmt_ohm(r_cc), "value_ohm": r_cc},
        "C1": {"kind": "cap", "value": _fmt_cap(ct)},
        "C2": {"kind": "cap", "value": _fmt_cap(c_cont)},
        "C3": {"kind": "cap", "value": _fmt_cap(c_dec)},
        "C4": {"kind": "cap", "value": _fmt_cap(c_bulk)},
        "D1": {"kind": "led", "value": "red"},
    }

    peripherals = [
        {"kind": "decoupling", "for": "U1", "value": "100nF",
         "net": "+5V", "distance_mm": 2.0},
        {"kind": "bulk", "net": "+5V", "value": "1uF"},
        {"kind": "timing_rc", "for": "U1", "RA": _fmt_ohm(ra),
         "RB": _fmt_ohm(rb), "CT": _fmt_cap(ct),
         "period_s": round(calc.astable_period(ra, rb, ct), 4)},
        {"kind": "led_drive", "led": "D1", "vs": 5.0, "vf": 1.9, "r_ohm": r_led},
    ]

    supply = {"rails": [{"name": "+5V", "source": "USB_VBUS",
                         "capacity_ma": 500, "tolerance": "±5%"}]}
    nc_pins = ["U1.3", "J1.A6", "J1.B6", "J1.A7", "J1.B7",
               "J1.A8", "J1.B8"]
    assumptions = list(spec_doc.get("assumptions") or [])
    assumptions.append({
        "id": f"A{len(assumptions)+1}",
        "text": f"定时网络取 RA={_fmt_ohm(ra)}, RB={_fmt_ohm(rb)}, CT={_fmt_cap(ct)}",
        "impact": "E24 取整后周期约 "
                  f"{calc.astable_period(ra, rb, ct):.3f}s，规则允许 ±10%",
        "needs_user": False,
    })
    return CircuitDesign(
        template="ne555_blinker_v1",
        parts=parts,
        nets=nets,
        peripherals=peripherals,
        supply=supply,
        instances=instances,
        assumptions=assumptions,
        params={"period_s": round(calc.astable_period(ra, rb, ct), 4),
                "ra_ohm": ra, "rb_ohm": rb, "ct_f": ct},
        nc_pins=nc_pins,
        timer_nets=["CAP"],
    )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_circuit_ne555.py -v`
Expected: 3 passed

- [ ] **Step 5: Commit**

```bash
git add hwagent/circuits tests/test_circuit_ne555.py
git commit -m "feat(circuits): template framework + verified 555 breathing topology"
```

---

### Task 5: CH340N USB-UART circuit template

**Files:**
- Create: `hwagent/circuits/ch340n.py`
- Test: `tests/test_circuit_ch340n.py`

**Interfaces:**
- Consumes: `CircuitDesign`, `PartReq`
- Produces: `build_ch340n(spec_doc) -> CircuitDesign`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_circuit_ch340n.py
from hwagent.circuits import build
from hwagent.planner.rules_fallback import plan


def test_ch340n_design_shape():
    spec = plan("USB Type-C转串口模块，用CH340N，带电源指示灯和TX/RX指示灯")
    d = build("ch340n_usb_uart_v1", spec)
    refs = {p.ref for p in d.parts}
    assert {"U1", "J1", "J2", "D1", "D2", "D3"} <= refs
    assert d.instances["U1"]["uart"] == {"tx": "TXD", "rx": "RXD"}
    assert d.instances["J2"]["uart"] == {"tx": "TXD", "rx": "RXD"}
    assert d.uart_links == [{"a": "U1", "b": "J2"}]


def test_ch340n_uart_cross_nets():
    spec = plan("CH340N 转串口")
    d = build("ch340n_usb_uart_v1", spec)
    assert "U1.6" in d.nets["UART_TX"] and "J2.3" in d.nets["UART_TX"]
    assert "U1.7" in d.nets["UART_RX"] and "J2.4" in d.nets["UART_RX"]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_circuit_ch340n.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'hwagent.circuits.ch340n'`

- [ ] **Step 3: Implement the CH340N template**

```python
# hwagent/circuits/ch340n.py
"""CH340N USB Type-C -> 5V UART bridge with power/TX/RX indicators.

Pin map verified live (lceda-pro 4.1.126, 2026-12-13):
CH340N C2977777: 1=UD+ 2=UD- 3=GND 4=RTS# 5=VCC 6=TXD 7=RXD 8=V3
Type-C C165948: A6/B6=D+ A7/B7=D- A5=CC1 B5=CC2 A4B9/B4A9=VBUS
"""
from __future__ import annotations

from .base import CircuitDesign, PartReq


def build_ch340n(spec_doc: dict) -> CircuitDesign:
    params = (spec_doc.get("design") or {}).get("params") or {}
    indicators = list(params.get("indicators") or ["power", "tx", "rx"])

    parts = [
        PartReq("U1", "ch340n_sop8", "ic", "CH340N", "usb_uart_bridge"),
        PartReq("J1", "usb_c_16p", "connector", "TYPE-C-31-M-12", "usb_device"),
        PartReq("J2", "hdr_1x4_254", "connector", "PZ254-1-04-Z-8.5", "uart_header"),
        PartReq("C1", "cap_100nf_0805", "cap", "100nF", "vcc_decoupling"),
        PartReq("C2", "cap_100nf_0805", "cap", "100nF", "v3_decoupling"),
        PartReq("R1", "res_5k1_0805", "resistor", "5.1k", "cc1_pulldown"),
        PartReq("R2", "res_5k1_0805", "resistor", "5.1k", "cc2_pulldown"),
        PartReq("R3", "res_2k4_0805", "resistor", "2.4k", "power_led_limit"),
        PartReq("R4", "res_2k4_0805", "resistor", "2.4k", "tx_led_limit"),
        PartReq("R5", "res_2k4_0805", "resistor", "2.4k", "rx_led_limit"),
        PartReq("D1", "led_red_0805", "led", "red", "power_led"),
        PartReq("D2", "led_red_0805", "led", "red", "tx_led"),
        PartReq("D3", "led_red_0805", "led", "red", "rx_led"),
    ]

    nets = {
        "+5V": ["J1.A4B9", "J1.B4A9", "U1.5", "C1.2", "R3.1", "R4.1",
                "R5.1", "J2.1"],
        "GND": ["J1.A1B12", "J1.B1A12", "J1.1", "J1.2", "J1.3", "J1.4",
                "U1.3", "C1.1", "C2.1", "R1.2", "R2.2", "D1.2", "J2.2"],
        "CC1": ["J1.A5", "R1.1"],
        "CC2": ["J1.B5", "R2.1"],
        "V3": ["U1.8", "C2.2"],
        "USB_DP": ["J1.A6", "J1.B6", "U1.1"],
        "USB_DN": ["J1.A7", "J1.B7", "U1.2"],
        "UART_TX": ["U1.6", "J2.3", "D2.2"],
        "UART_RX": ["U1.7", "J2.4", "D3.2"],
        "PWR_A": ["R3.2", "D1.1"],
        "TX_A": ["R4.2", "D2.1"],
        "RX_A": ["R5.2", "D3.1"],
    }

    instances = {
        "U1": {"kind": "ic", "value": "CH340N", "rail": "+5V",
               "current_ma": 12, "uart": {"tx": "TXD", "rx": "RXD"}},
        "J1": {"kind": "connector", "value": "TYPE-C-31-M-12"},
        "J2": {"kind": "connector", "value": "PZ254-1-04-Z-8.5",
               "uart": {"tx": "TXD", "rx": "RXD"}},
        "C1": {"kind": "cap", "value": "100nF"},
        "C2": {"kind": "cap", "value": "100nF"},
        "R1": {"kind": "resistor", "value": "5.1k", "value_ohm": 5100},
        "R2": {"kind": "resistor", "value": "5.1k", "value_ohm": 5100},
        "R3": {"kind": "resistor", "value": "2.4k", "value_ohm": 2400},
        "R4": {"kind": "resistor", "value": "2.4k", "value_ohm": 2400},
        "R5": {"kind": "resistor", "value": "2.4k", "value_ohm": 2400},
        "D1": {"kind": "led", "value": "red"},
        "D2": {"kind": "led", "value": "red"},
        "D3": {"kind": "led", "value": "red"},
    }

    peripherals = [
        {"kind": "decoupling", "for": "U1", "value": "100nF",
         "net": "+5V", "distance_mm": 2.0},
        {"kind": "led_drive", "led": "D1", "vs": 5.0, "vf": 1.9, "r_ohm": 2400},
        {"kind": "led_drive", "led": "D2", "vs": 5.0, "vf": 1.9, "r_ohm": 2400},
        {"kind": "led_drive", "led": "D3", "vs": 5.0, "vf": 1.9, "r_ohm": 2400},
    ]

    supply = {"rails": [{"name": "+5V", "source": "USB_VBUS",
                         "capacity_ma": 500, "tolerance": "±5%"}]}
    assumptions = list(spec_doc.get("assumptions") or [])
    assumptions.append({
        "id": f"A{len(assumptions)+1}",
        "text": "指示灯为低电平点亮：TX/RX LED 阴极接 TXD/RXD",
        "impact": "空闲时 LED 熄灭；若需要常亮指示，改为接 GND",
        "needs_user": False,
    })
    return CircuitDesign(
        template="ch340n_usb_uart_v1",
        parts=parts,
        nets=nets,
        peripherals=peripherals,
        supply=supply,
        instances=instances,
        assumptions=assumptions,
        params={"indicators": indicators},
        nc_pins=["U1.4", "J1.A8", "J1.B8"],
        uart_links=[{"a": "U1", "b": "J2"}],
        level_pairs=[],
    )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_circuit_ch340n.py -v`
Expected: 2 passed

- [ ] **Step 5: Commit**

```bash
git add hwagent/circuits/ch340n.py tests/test_circuit_ch340n.py
git commit -m "feat(circuits): CH340N USB-UART template with verified pin map"
```

---

### Task 6: Part catalog, selector, and live-query cache

**Files:**
- Create: `hardware-knowledge/parts/catalog.json`
- Create: `hwagent/parts/__init__.py`
- Create: `hwagent/parts/catalog.py`
- Create: `hwagent/parts/selector.py`
- Create: `hwagent/parts/live.py`
- Test: `tests/test_parts.py`

**Interfaces:**
- Consumes: `PartReq`, `hwagent.errors.DesignError`
- Produces: `Catalog.load(path) -> Catalog`; `Catalog.get(key) -> dict`; `Catalog.by_lcsc(lcsc)`; `Catalog.search(q) -> list[dict]`; `Catalog.keys() -> set[str]`; `select(parts, catalog) -> Selection`; `Selection.parts: dict[str, SelectedPart]`; `SelectedPart.part`, `.alternatives`; `refresh_cache(adapter, queries, cache_path) -> dict`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_parts.py
import json
from pathlib import Path

import pytest

from hwagent.circuits.base import PartReq
from hwagent.errors import DesignError
from hwagent.parts.catalog import Catalog
from hwagent.parts.selector import select

CAT = Path(__file__).resolve().parents[1] / "hardware-knowledge/parts/catalog.json"


def test_catalog_loads_and_finds():
    c = Catalog.load(CAT)
    assert c.get("tlc555_soic8")["lcsc"] == "C7707"
    assert c.by_lcsc("C2977777")["mpn"] == "CH340N"
    assert any(x["lcsc"] == "C5162234" for x in c.search("RGB"))


def test_selection_is_deterministic():
    c = Catalog.load(CAT)
    reqs = [PartReq("U1", "tlc555_soic8", "ic"),
            PartReq("R1", "res_100k_0805", "resistor")]
    s1 = select(reqs, c)
    s2 = select(reqs, c)
    assert list(s1.parts) == list(s2.parts)
    assert s1.parts["U1"].part["lcsc"] == "C7707"
    assert s1.parts["U1"].alternatives == []


def test_unknown_key_is_design_error():
    c = Catalog.load(CAT)
    with pytest.raises(DesignError):
        select([PartReq("U9", "no_such_part", "ic")], c)


def test_catalog_rejects_bad_lcsc(tmp_path):
    bad = tmp_path / "cat.json"
    bad.write_text(json.dumps({"schema_version": 1, "entries": {
        "x": {"key": "x", "lcsc": "BAD", "kind": "ic", "package": "X",
              "price_cny": 1, "price_source": "estimate",
              "source": "test", "verified_at": "2026-12-13"}}}))
    with pytest.raises(DesignError):
        Catalog.load(bad)


def test_live_refresh_writes_cache(tmp_path):
    from hwagent.parts.live import refresh_cache

    class FakeAdapter:
        def lib_get_by_lcsc(self, lcsc):
            return {"lcsc": lcsc, "mpn": "TLC555QDRG4", "price_cny": 1.6}

    cache = tmp_path / "parts_cache.json"
    out = refresh_cache(FakeAdapter(), ["C7707"], cache)
    assert out["results"]["C7707"]["mpn"] == "TLC555QDRG4"
    assert json.loads(cache.read_text())["results"]["C7707"]["lcsc"] == "C7707"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_parts.py -v`
Expected: FAIL with `FileNotFoundError` for `hardware-knowledge/parts/catalog.json`

- [ ] **Step 3: Create the catalog data**

```json
{
  "schema_version": 1,
  "updated_at": "2026-12-13",
  "library_uuid": "0819f05c4eef4c71ace90d822a990e87",
  "entries": {
    "tlc555_soic8": {
      "key": "tlc555_soic8", "lcsc": "C7707", "mpn": "TLC555QDRG4",
      "name": "CMOS定时器 2-15V", "kind": "ic", "package": "SOIC-8",
      "pins": ["1","2","3","4","5","6","7","8"],
      "pin_map": {"GND":"1","TRIG":"2","OUT":"3","RESET":"4","CONT":"5","THRES":"6","DISCH":"7","VDD":"8"},
      "device_uuid": "d735d44743904633b4aa349f9c934899",
      "symbol": {"uuid": "cf982bbf0b5e46afa9f895e112c1f505", "name": ""},
      "footprint": {"uuid": "2e6932429ae745aea190762fe65ff34b"},
      "price_cny": 1.6, "price_source": "estimate",
      "verified_at": "2026-12-10",
      "source": "examples/555-breathing-led/bom-verified.json"
    },
    "ao3400a_sot23": {
      "key": "ao3400a_sot23", "lcsc": "C20917", "mpn": "AO3400A",
      "name": "N沟道 MOSFET 30V", "kind": "mosfet", "package": "SOT-23-3",
      "pins": ["1","2","3"], "pin_map": {"G":"1","S":"2","D":"3"},
      "device_uuid": "2b6cc05daeb34c16b9e00706a375fc9f",
      "symbol": {"uuid": "797c499756fa423ab81653205133cd20", "name": "AO3400A"},
      "footprint": {"uuid": "bdad16194d454cb292a50525f39c3ffd"},
      "price_cny": 0.15, "price_source": "estimate",
      "verified_at": "2026-12-10",
      "source": "examples/555-breathing-led/bom-verified.json"
    },
    "usb_c_16p": {
      "key": "usb_c_16p", "lcsc": "C165948", "mpn": "TYPE-C-31-M-12",
      "name": "Type-C 母 卧贴 16P", "kind": "connector", "package": "USB-C-SMD",
      "pins": ["A1B12","A4B9","B8","A5","B7","A6","A7","B6","A8","B5","B4A9","B1A12","1","2","3","4"],
      "pin_map": {"GND":["A1B12","B1A12","1","2","3","4"],
                   "VBUS":["A4B9","B4A9"], "CC1":["A5"], "CC2":["B5"],
                   "D_POS":["A6","B6"], "D_NEG":["A7","B7"], "SBU":["A8","B8"]},
      "device_uuid": "74d31c19993b4b9581f3175a7da4b280",
      "symbol": {"uuid": "8de51be61d8845edaaae6c1109a76c83", "name": ""},
      "footprint": {"uuid": "6be549a13f5d4c07a7d9efa614d32ed9"},
      "price_cny": 0.8, "price_source": "estimate",
      "verified_at": "2026-12-10",
      "source": "examples/555-breathing-led/bom-verified.json"
    },
    "ch340n_sop8": {
      "key": "ch340n_sop8", "lcsc": "C2977777", "mpn": "CH340N",
      "name": "USB转串口芯片CH340", "kind": "ic", "package": "SOP-8",
      "pins": ["1","2","3","4","5","6","7","8"],
      "pin_map": {"UD_P":"1","UD_N":"2","GND":"3","RTS":"4","VCC":"5","TXD":"6","RXD":"7","V3":"8"},
      "device_uuid": "325695eb60964188af26323ab2a1a9ff",
      "symbol": {"uuid": "2113e3c6f65a42489cd7b8c76623e609", "name": ""},
      "footprint": {"uuid": "9a7a99f8efd1447bb8a97e5685d724e2"},
      "price_cny": 1.3, "price_source": "estimate",
      "verified_at": "2026-12-13",
      "source": "lceda-pro 4.1.126 lib_Device.search + lib_Symbol.getGeometry"
    },
    "hdr_1x4_254": {
      "key": "hdr_1x4_254", "lcsc": "C2894927", "mpn": "PZ254-1-04-Z-8.5",
      "name": "1x4P 间距2.54mm 方针 直插", "kind": "connector", "package": "HDR-TH-4P",
      "pins": ["1","2","3","4"], "pin_map": {"P1":"1","P2":"2","P3":"3","P4":"4"},
      "device_uuid": "86a80418ffe347fab708c43cbf684641",
      "symbol": {"uuid": "1ab80f8eb7994327acba76fd36eeef2e", "name": "PZ254-1-04-Z-8.5"},
      "footprint": {"uuid": null},
      "price_cny": 0.2, "price_source": "estimate",
      "verified_at": "2026-12-13",
      "source": "lceda-pro 4.1.126 lib_Device.search"
    },
    "res_68r_0805": {
      "key": "res_68r_0805", "lcsc": "C229241", "mpn": "AC0805JR-0768RL",
      "name": "68Ω ±5% 0805", "kind": "resistor", "package": "0805",
      "pins": ["1","2"], "pin_map": {"1":"1","2":"2"},
      "device_uuid": "2a1905bb5ac542d7ace104c604ae6180",
      "symbol": {"uuid": null, "name": "AC0805JR-0768RL"},
      "footprint": {"uuid": null},
      "price_cny": 0.01, "price_source": "estimate",
      "verified_at": "2026-12-10", "source": "examples/555-breathing-led/bom-verified.json"
    },
    "res_100r_0805": {
      "key": "res_100r_0805", "lcsc": "C4046643", "mpn": "RC0805FR-13100RL",
      "name": "100Ω ±1% 0805", "kind": "resistor", "package": "0805",
      "pins": ["1","2"], "pin_map": {"1":"1","2":"2"},
      "device_uuid": "cdc3529924f342f6b70a2bd9cf221713",
      "symbol": {"uuid": null, "name": "RC0805FR-13100RL"},
      "footprint": {"uuid": null},
      "price_cny": 0.01, "price_source": "estimate",
      "verified_at": "2026-12-10", "source": "examples/555-breathing-led/bom-verified.json"
    },
    "res_150r_0805": {
      "key": "res_150r_0805", "lcsc": "C380887", "mpn": "SYLE0805JN150RP",
      "name": "150Ω ±5% 0805", "kind": "resistor", "package": "0805",
      "pins": ["1","2"], "pin_map": {"1":"1","2":"2"},
      "device_uuid": "07f6dfec014d41aa983f92b8aee1f2c9",
      "symbol": {"uuid": null, "name": "SYLE0805JN150RP"},
      "footprint": {"uuid": null},
      "price_cny": 0.01, "price_source": "estimate",
      "verified_at": "2026-12-10", "source": "examples/555-breathing-led/bom-verified.json"
    },
    "res_2k4_0805": {
      "key": "res_2k4_0805", "lcsc": "C325860", "mpn": "RMC08052.4K5%N",
      "name": "2.4kΩ ±5% 0805", "kind": "resistor", "package": "0805",
      "pins": ["1","2"], "pin_map": {"1":"1","2":"2"},
      "device_uuid": "9c43490d67d94a089bb110eed856be26",
      "symbol": {"uuid": null, "name": "RMC08052.4K5%N"},
      "footprint": {"uuid": null},
      "price_cny": 0.01, "price_source": "estimate",
      "verified_at": "2026-12-10", "source": "examples/555-breathing-led/bom-verified.json"
    },
    "res_5k1_0805": {
      "key": "res_5k1_0805", "lcsc": "C269748", "mpn": "RMC08055.1K1%N",
      "name": "5.1kΩ ±1% 0805", "kind": "resistor", "package": "0805",
      "pins": ["1","2"], "pin_map": {"1":"1","2":"2"},
      "device_uuid": "0ccaeef8c1ae431098ad1a57e2f5f352",
      "symbol": {"uuid": null, "name": "RMC08055.1K1%N"},
      "footprint": {"uuid": null},
      "price_cny": 0.01, "price_source": "estimate",
      "verified_at": "2026-12-10", "source": "examples/555-breathing-led/bom-verified.json"
    },
    "res_10k_0805": {
      "key": "res_10k_0805", "lcsc": "C269742", "mpn": "RMC080510K1%N",
      "name": "10kΩ ±1% 0805", "kind": "resistor", "package": "0805",
      "pins": ["1","2"], "pin_map": {"1":"1","2":"2"},
      "device_uuid": "f1a2111e4a5342f28f84fd4c297ea099",
      "symbol": {"uuid": "331531c6da6745ebbd29dfeb42bf167c", "name": "RMC080510K1%N"},
      "footprint": {"uuid": null},
      "price_cny": 0.01, "price_source": "estimate",
      "verified_at": "2026-12-13", "source": "lceda-pro 4.1.126 lib_Device.search"
    },
    "res_100k_0805": {
      "key": "res_100k_0805", "lcsc": "C17407", "mpn": "0805W8F1003T5E",
      "name": "100kΩ ±1% 0805", "kind": "resistor", "package": "0805",
      "pins": ["1","2"], "pin_map": {"1":"1","2":"2"},
      "device_uuid": "cc23429f5a564cbea3eb53750a9d4ee2",
      "symbol": {"uuid": null, "name": "0805W8F1003T5E"},
      "footprint": {"uuid": null},
      "price_cny": 0.01, "price_source": "estimate",
      "verified_at": "2026-12-10", "source": "examples/555-breathing-led/bom-verified.json"
    },
    "res_1m5_0805": {
      "key": "res_1m5_0805", "lcsc": "C229151", "mpn": "AC0805JR-071M5L",
      "name": "1.5MΩ ±5% 0805", "kind": "resistor", "package": "0805",
      "pins": ["1","2"], "pin_map": {"1":"1","2":"2"},
      "device_uuid": "e320488a0a334cf8a7d6eba36a49200d",
      "symbol": {"uuid": null, "name": "AC0805JR-071M5L"},
      "footprint": {"uuid": null},
      "price_cny": 0.01, "price_source": "estimate",
      "verified_at": "2026-12-10", "source": "examples/555-breathing-led/bom-verified.json"
    },
    "cap_100nf_0805": {
      "key": "cap_100nf_0805", "lcsc": "C161112", "mpn": "GCG21BR91H104KA03L",
      "name": "100nF 50V 0805", "kind": "cap", "package": "0805",
      "pins": ["1","2"], "pin_map": {"1":"1","2":"2"},
      "device_uuid": "70e92db2fad543578a5ffbd366bb0c61",
      "symbol": {"uuid": null, "name": "GCG21BR91H104KA03L"},
      "footprint": {"uuid": null},
      "price_cny": 0.02, "price_source": "estimate",
      "verified_at": "2026-12-10", "source": "examples/555-breathing-led/bom-verified.json"
    },
    "cap_1uf_0805": {
      "key": "cap_1uf_0805", "lcsc": "C141772", "mpn": "CT41G-0805-2X1-50V-1uF-K(N)",
      "name": "1uF 50V 0805", "kind": "cap", "package": "0805",
      "pins": ["1","2"], "pin_map": {"1":"1","2":"2"},
      "device_uuid": "38a2a254e816493eaf107e20ba91efc0",
      "symbol": {"uuid": null, "name": "CT41G-0805-2X1-50V-1uF-K(N)"},
      "footprint": {"uuid": null},
      "price_cny": 0.03, "price_source": "estimate",
      "verified_at": "2026-12-10", "source": "examples/555-breathing-led/bom-verified.json"
    },
    "led_red_0805": {
      "key": "led_red_0805", "lcsc": "C2295", "mpn": "KT-0805R",
      "name": "红色 LED 0805", "kind": "led", "package": "0805",
      "pins": ["1","2"], "pin_map": {"A":"1","K":"2"},
      "device_uuid": "1d7a0591eee2425b90fe439ede815318",
      "symbol": {"uuid": null, "name": "KT-0805R"},
      "footprint": {"uuid": null},
      "price_cny": 0.06, "price_source": "estimate",
      "verified_at": "2026-12-10", "source": "examples/555-breathing-led/bom-verified.json"
    },
    "rgb_led_0606": {
      "key": "rgb_led_0606", "lcsc": "C5162234", "mpn": "E6C0606RGYC3UDA",
      "name": "0606 全彩 RGB LED 4P", "kind": "led", "package": "LED-SMD-4P",
      "pins": ["1","2","3","4"],
      "pin_map": {"ANODE":"2","K1":"1","K2":"3","K3":"4"},
      "device_uuid": "8533e4f551bd4b20965778d2eac1e48c",
      "symbol": {"uuid": "04afffbee6974dfcbb4cdf5ba099e06d", "name": "E6C0606RGYC3UDA"},
      "footprint": {"uuid": null},
      "price_cny": 0.35, "price_source": "estimate",
      "verified_at": "2026-12-13",
      "source": "lceda-pro 4.1.126 lib_Device.search + lib_Symbol.getGeometry"
    },
    "sw_tact_ts1187": {
      "key": "sw_tact_ts1187", "lcsc": "C2885180", "mpn": "TS-1187A-B-E-B",
      "name": "5.1x5.1x2.5mm 立贴 轻触开关", "kind": "switch", "package": "SW-SMD-4P",
      "pins": ["1","2","3","4"],
      "pin_map": {"A":["1","2"],"B":["3","4"]},
      "device_uuid": "c18fad70bdbe459ba661765fe729dd03",
      "symbol": {"uuid": "604b8475580049b9806946c2c2001b46", "name": "TS-1187A-B-E-B"},
      "footprint": {"uuid": null},
      "price_cny": 0.25, "price_source": "estimate",
      "verified_at": "2026-12-13", "source": "lceda-pro 4.1.126 lib_Device.search"
    }
  }
}
```

- [ ] **Step 4: Implement catalog, selector, and live cache**

```python
# hwagent/parts/__init__.py
"""Part catalog + deterministic selection + live-query cache."""
```

```python
# hwagent/parts/catalog.py
"""Provenance-tagged part catalog (design §7 lib_query, §5.13 L2)."""
from __future__ import annotations

import json
import re
from pathlib import Path

from ..errors import DesignError

LCSC_RE = re.compile(r"^C\d{3,}$")
REQUIRED = ("key", "lcsc", "kind", "package", "price_cny",
            "price_source", "source", "verified_at")


class Catalog:
    def __init__(self, doc: dict):
        self.doc = doc
        self.entries: dict[str, dict] = doc.get("entries") or {}

    @classmethod
    def load(cls, path: str | Path) -> "Catalog":
        p = Path(path)
        if not p.exists():
            raise DesignError(f"器件目录不存在: {p}")
        doc = json.loads(p.read_text(encoding="utf-8"))
        cat = cls(doc)
        cat.validate()
        return cat

    def validate(self) -> None:
        for key, part in self.entries.items():
            for field in REQUIRED:
                if field not in part:
                    raise DesignError(f"catalog {key}: 缺少字段 {field}")
            if part["key"] != key:
                raise DesignError(f"catalog {key}: key 字段不一致")
            if not LCSC_RE.match(str(part["lcsc"])):
                raise DesignError(f"catalog {key}: 非法 LCSC {part['lcsc']!r}")
            if part["price_source"] not in ("verified", "estimate", "unavailable"):
                raise DesignError(f"catalog {key}: price_source 非法")

    def get(self, key: str) -> dict:
        if key not in self.entries:
            raise DesignError(f"未知器件键: {key}")
        return self.entries[key]

    def by_lcsc(self, lcsc: str) -> dict | None:
        for part in self.entries.values():
            if part["lcsc"] == lcsc:
                return part
        return None

    def search(self, query: str) -> list[dict]:
        q = query.lower()
        out = []
        for part in self.entries.values():
            hay = " ".join(str(part.get(k, "")) for k in
                           ("key", "lcsc", "mpn", "name", "package")).lower()
            if q in hay:
                out.append(part)
        return sorted(out, key=lambda p: p["key"])

    def keys(self) -> set[str]:
        return set(self.entries)

    def pin_numbers(self, key: str) -> set[str]:
        part = self.get(key)
        pins = part.get("pins") or []
        if pins:
            return {str(p) for p in pins}
        out: set[str] = set()
        for v in (part.get("pin_map") or {}).values():
            if isinstance(v, list):
                out.update(str(x) for x in v)
            else:
                out.add(str(v))
        return out
```

```python
# hwagent/parts/selector.py
"""Deterministic part selection with alternatives (BOM fallback)."""
from __future__ import annotations

from dataclasses import dataclass, field

from ..circuits.base import PartReq
from ..errors import DesignError
from .catalog import Catalog


@dataclass
class SelectedPart:
    req: PartReq
    part: dict
    alternatives: list[dict] = field(default_factory=list)


@dataclass
class Selection:
    parts: dict[str, SelectedPart]
    warnings: list[str] = field(default_factory=list)

    def bom(self) -> list[dict]:
        rows = []
        for ref, sel in sorted(self.parts.items()):
            p = sel.part
            rows.append({"ref": ref, "lcsc": p["lcsc"], "mpn": p["mpn"],
                         "name": p.get("name", ""), "package": p["package"],
                         "qty": 1, "price_cny": p["price_cny"],
                         "price_source": p["price_source"]})
        return rows

    def total_cost_cny(self) -> float:
        return round(sum(sel.part["price_cny"] for sel in self.parts.values()), 4)


def _score(part: dict) -> tuple:
    verified = 0 if part.get("source", "").startswith("lceda-pro") else 1
    price = part.get("price_cny")
    price = price if isinstance(price, (int, float)) else 1e9
    package_pref = 0 if str(part.get("package", "")).startswith(("0805", "SOT", "SOIC",
                                                                 "SOP", "USB", "HDR")) else 1
    return (verified, price, package_pref, part["lcsc"])


def select(reqs: list[PartReq], catalog: Catalog) -> Selection:
    parts: dict[str, SelectedPart] = {}
    warnings: list[str] = []
    for req in reqs:
        chosen = catalog.get(req.key)
        # Equivalents are explicit data, never "any part of the same kind".
        alternatives = [catalog.get(k) for k in chosen.get("alternatives", [])]
        alternatives = sorted(alternatives, key=_score)
        if chosen.get("price_source") != "verified":
            warnings.append(
                f"{req.ref} {chosen['lcsc']}: 价格来源={chosen['price_source']}，成本为估算")
        parts[req.ref] = SelectedPart(req=req, part=chosen,
                                      alternatives=alternatives)
    return Selection(parts=parts, warnings=warnings)
```

```python
# hwagent/parts/live.py
"""Optional live lib_query refresh. Cache only; never mutates the catalog."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

from ..fsutil import atomic_write_text
import json


class LibQueryAdapter(Protocol):
    def lib_search(self, query: str) -> list[dict]: ...
    def lib_get_by_lcsc(self, lcsc: str) -> dict | None: ...


def refresh_cache(adapter: LibQueryAdapter, lcsc_ids: list[str],
                  cache_path: str | Path) -> dict:
    results: dict[str, dict] = {}
    for lcsc in lcsc_ids:
        try:
            part = adapter.lib_get_by_lcsc(lcsc)
        except Exception as e:  # noqa: BLE001 - cache best effort
            results[lcsc] = {"lcsc": lcsc, "error": str(e)[:200]}
            continue
        if part:
            results[lcsc] = dict(part, lcsc=lcsc)
    out = {"fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "results": results}
    atomic_write_text(Path(cache_path),
                      json.dumps(out, ensure_ascii=False, indent=2))
    return out
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `python -m pytest tests/test_parts.py -v`
Expected: 5 passed

- [ ] **Step 6: Commit**

```bash
git add hardware-knowledge/parts hwagent/parts tests/test_parts.py
git commit -m "feat(parts): provenance-tagged catalog, selector, live-query cache"
```

---

### Task 7: Netlist/board-model builder + consistency gate + Protel export

**Files:**
- Create: `hwagent/netlist.py`
- Test: `tests/test_netlist.py`

**Interfaces:**
- Consumes: `CircuitDesign`, `Selection`, `Catalog`, `hwagent.knowledge.interface_check.check_path`
- Produces: `BuildResult(board_doc, netlist_doc, warnings)`; `build(spec_doc, design, selection, catalog) -> BuildResult`; `validate_consistency(board_doc, catalog) -> list[str]`; `to_protel(netlist_doc) -> str`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_netlist.py
from pathlib import Path

from hwagent.circuits import build as build_circuit
from hwagent.knowledge.interface_check import check_path
from hwagent.netlist import build, to_protel, validate_consistency
from hwagent.parts.catalog import Catalog
from hwagent.parts.selector import select
from hwagent.planner.rules_fallback import plan

ROOT = Path(__file__).resolve().parents[1]
CAT = Catalog.load(ROOT / "hardware-knowledge/parts/catalog.json")
RULES = ROOT / "hardware-knowledge/interfaces"


def _build(prompt):
    spec = plan(prompt)
    design = build_circuit(spec["design"]["circuit"], spec)
    sel = select(design.parts, CAT)
    return spec, build(spec, design, sel, CAT)


def test_555_board_builds_and_passes_rules():
    spec, res = _build("5V USB 555 呼吸灯，板子 30x20mm，成本 10 元")
    assert len(res.board_doc["instances"]) == 14
    assert len(res.board_doc["nets"]) == 10
    assert validate_consistency(res.board_doc, CAT) == []
    check = check_path(type("B", (), {"doc": res.board_doc,
                                      "instances": res.board_doc["instances"],
                                      "nets": res.board_doc["nets"],
                                      "peripherals": res.board_doc["peripherals"],
                                      "rails": res.board_doc["supply"]["rails"],
                                      "inst": lambda self, r: self.instances.get(r, {}),
                                      "net_members": lambda self, n: self.nets.get(n, []),
                                      "refs_on_net": lambda self, n: [m.split(".")[0] for m in self.nets.get(n, [])],
                                      "nets_of_ref": lambda self, r: [n for n, ms in self.nets.items() if any(m.split(".")[0] == r for m in ms)],
                                      "pin_net": lambda self, r, p: next((n for n, ms in self.nets.items() if f"{r}.{p}" in ms), None),
                                      "peripheral": lambda self, k: [p for p in self.peripherals if p.get("kind") == k]})
                  if False else None, [])
    # Use the real BoardModel wrapper instead of a duck type:
    from hwagent.board import board_from_dict
    check = check_path(board_from_dict(res.board_doc), [str(RULES)])
    assert check["summary"]["pass"] is True


def test_ch340n_board_builds_and_passes_uart_cross():
    spec, res = _build("USB Type-C转串口模块，用CH340N，带电源指示灯和TX/RX指示灯")
    assert len(res.board_doc["instances"]) == 13
    assert len(res.board_doc["nets"]) == 12
    assert validate_consistency(res.board_doc, CAT) == []
    from hwagent.board import board_from_dict
    check = check_path(board_from_dict(res.board_doc), [str(RULES)])
    assert check["summary"]["pass"] is True
    assert not [f for f in check["findings"] if f["rule_id"] == "BUS-001"]


def test_consistency_rejects_unknown_ref():
    _, res = _build("555 呼吸灯")
    bad = {"instances": res.board_doc["instances"],
           "nets": dict(res.board_doc["nets"]), "nc_pins": []}
    bad["nets"]["GND"] = bad["nets"]["GND"] + ["U9.1"]
    errs = validate_consistency(bad, CAT)
    assert any("U9" in e for e in errs)


def test_protel_export_contains_nets():
    _, res = _build("555 呼吸灯")
    text = to_protel(res.netlist_doc)
    assert "(GND" in text and "(CAP" in text and "U1 6" in text
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_netlist.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'hwagent.netlist'`

- [ ] **Step 3: Implement the netlist builder**

```python
# hwagent/netlist.py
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
            key = inst.get("device_uuid") or inst.get("mpn")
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
```

> **Note for the implementer:** the test's first, unused duck-type block is deliberately harmless (`if False`); the real assertion below it uses `hwagent.board.board_from_dict`. Delete the dead block while writing the test if you prefer.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_netlist.py -v`
Expected: 4 passed

- [ ] **Step 5: Commit**

```bash
git add hwagent/netlist.py tests/test_netlist.py
git commit -m "feat(netlist): board-model build, consistency gate, Protel export"
```

---

### Task 8: Constraint ledger build + locked-constraint enforcement

**Files:**
- Modify: `hwagent/ledger.py`
- Test: `tests/test_ledger_build.py`

**Interfaces:**
- Consumes: `hwagent.knowledge.loader.validate_doc`
- Produces: `build_ledger(spec_doc, board_doc) -> dict`; `check_locked(ledger_doc, delta: list[dict]) -> list[dict]`; existing `load_ledger`, `validate_ledger`, `locked_constraints` stay.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_ledger_build.py
from hwagent.ledger import build_ledger, check_locked, validate_ledger


def _spec():
    return {"spec": {"dimensions": {"max_mm": [30, 20], "layers": 2},
                     "cost": {"cny_max": 10}}}


def _board():
    return {"instances": {"U1": {"lcsc": "C7707", "kind": "ic"},
                          "J1": {"lcsc": "C165948", "kind": "connector"}},
            "nets": {"+5V": ["J1.A4B9", "U1.8"], "GND": ["J1.A1B12", "U1.1"]}}


def test_ledger_locks_user_dimensions():
    doc = build_ledger(_spec(), _board())
    validate_ledger(doc)
    outline = [c for c in doc["constraints"] if c["type"] == "board_outline"][0]
    assert outline["locked"] is True
    assert outline["value"]["width_mm"] == 30
    assert outline["source"] == "user"


def test_component_selection_is_not_locked_by_default():
    doc = build_ledger(_spec(), _board())
    sel = [c for c in doc["constraints"] if c["type"] == "component_selection"]
    assert len(sel) == 2 and all(c["locked"] is False for c in sel)


def test_locked_conflict_detected():
    doc = build_ledger(_spec(), _board())
    conflicts = check_locked(doc, [
        {"type": "board_outline", "value": {"width_mm": 40, "height_mm": 30}},
        {"type": "cost_limit", "value": {"cny": 20}},
    ])
    assert len(conflicts) == 1
    assert "board_outline" in conflicts[0]["constraint_type"]


def test_same_value_is_not_conflict():
    doc = build_ledger(_spec(), _board())
    assert check_locked(doc, [{"type": "board_outline",
                               "value": {"width_mm": 30, "height_mm": 20}}]) == []
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_ledger_build.py -v`
Expected: FAIL with `ImportError: cannot import name 'build_ledger'`

- [ ] **Step 3: Extend `hwagent/ledger.py`**

```python
# hwagent/ledger.py  (replace file, keeping the existing loaders)
"""Constraint ledger (design §5.1): load, validate, build, lock enforcement."""
from __future__ import annotations

from pathlib import Path

from .knowledge.loader import detect_kind, load_file, validate_doc


def load_ledger(path: str | Path) -> dict:
    doc = load_file(path)
    if detect_kind(doc) != "ledger":
        doc = {"constraints": doc.get("constraints", doc if isinstance(doc, list) else [])}
    doc.setdefault("constraints", [])
    return doc


def validate_ledger(doc: dict) -> bool:
    return validate_doc(doc, "ledger")


def locked_constraints(doc: dict) -> list:
    return [c for c in doc.get("constraints", []) if c.get("locked")]


def build_ledger(spec_doc: dict, board_doc: dict) -> dict:
    spec = spec_doc.get("spec") or {}
    dims = spec.get("dimensions") or {}
    w, h = (dims.get("max_mm") or [50, 40])[:2]
    layers = int(dims.get("layers", 2))
    cost = (spec.get("cost") or {}).get("cny_max")
    constraints = [
        {"id": "CONST-BOARD-001", "type": "board_outline",
         "value": {"width_mm": w, "height_mm": h, "shape": "rect"},
         "locked": True, "source": "user", "origin": "用户构想指定"},
        {"id": "CONST-LAYER-001", "type": "layer_count",
         "value": {"layers": layers}, "locked": True, "source": "user",
         "origin": "用户构想指定"},
    ]
    if cost is not None:
        constraints.append({
            "id": "CONST-COST-001", "type": "cost_limit",
            "value": {"cny": float(cost)}, "locked": False, "source": "user",
            "origin": "用户构想指定"})
    for ref, inst in sorted((board_doc.get("instances") or {}).items()):
        if inst.get("lcsc"):
            constraints.append({
                "id": f"CONST-SEL-{ref}", "type": "component_selection",
                "value": {"ref": ref, "lcsc": inst["lcsc"]},
                "locked": False, "source": "derived",
                "origin": "确定性选型"})
    for net in ("+5V", "GND"):
        if net in (board_doc.get("nets") or {}):
            width = 0.8 if net in ("+5V", "GND") else 0.25
            constraints.append({
                "id": f"CONST-NET-{net}", "type": "net_rule",
                "value": {"net": net, "width_mm": width},
                "locked": False, "source": "knowledge",
                "origin": "电源/地线宽规则"})
    return {"schema_version": 1, "kind": "ledger", "constraints": constraints}


def check_locked(ledger_doc: dict, delta: list[dict]) -> list[dict]:
    conflicts: list[dict] = []
    locked = {(c["type"], c["id"]): c for c in locked_constraints(ledger_doc)}
    for change in delta:
        ctype = change.get("type")
        for (ltype, lid), con in locked.items():
            if ltype != ctype and lid != change.get("id"):
                continue
            if ltype == ctype and con.get("value") != change.get("value"):
                conflicts.append({"constraint_id": lid,
                                  "constraint_type": ctype,
                                  "locked_value": con.get("value"),
                                  "requested": change.get("value")})
    return conflicts
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_ledger_build.py -v`
Expected: 4 passed

- [ ] **Step 5: Commit**

```bash
git add hwagent/ledger.py tests/test_ledger_build.py
git commit -m "feat(ledger): build constraints and enforce locked values"
```

---

### Task 9: Checkpoints, atomic transaction, restore

**Files:**
- Create: `hwagent/safety.py`
- Test: `tests/test_safety.py`

**Interfaces:**
- Consumes: `fsutil.tree_hashes`, `fsutil.sha256_file`, `fsutil.atomic_write_text`
- Produces: `checkpoint(project_root, label="manual") -> Path`; `apply_files(project_root, files: dict[str, str|bytes], label="apply", validator=None) -> Path`; `restore(project_root, checkpoint_path) -> dict`; `VerifyFailed` is not needed (use `HwagentError`).

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_safety.py
import json

import pytest

from hwagent.errors import HwagentError
from hwagent.safety import apply_files, checkpoint, restore


def test_checkpoint_copies_files(tmp_path):
    (tmp_path / "a.yaml").write_text("one")
    ck = checkpoint(tmp_path, "t1")
    assert (ck / "a.yaml").read_text() == "one"
    assert (ck / "manifest.json").exists()


def test_apply_files_writes_atomically(tmp_path):
    (tmp_path / "a.yaml").write_text("one")
    apply_files(tmp_path, {"a.yaml": "two", "b.txt": "new"}, "t")
    assert (tmp_path / "a.yaml").read_text() == "two"
    assert (tmp_path / "b.txt").read_text() == "new"
    assert len(list((tmp_path / "checkpoints").iterdir())) == 1


def test_validator_failure_rolls_back(tmp_path):
    (tmp_path / "a.yaml").write_text("one")

    def bad(staging):
        raise HwagentError("bad")

    with pytest.raises(HwagentError):
        apply_files(tmp_path, {"a.yaml": "two"}, "t", validator=bad)
    assert (tmp_path / "a.yaml").read_text() == "one"


def test_restore_brings_back_checkpoint(tmp_path):
    (tmp_path / "a.yaml").write_text("one")
    ck = checkpoint(tmp_path, "before")
    (tmp_path / "a.yaml").write_text("two")
    restore(tmp_path, ck)
    assert (tmp_path / "a.yaml").read_text() == "one"


def test_restore_rejects_tampered_manifest(tmp_path):
    (tmp_path / "a.yaml").write_text("one")
    ck = checkpoint(tmp_path, "before")
    (ck / "a.yaml").write_text("tampered")
    with pytest.raises(HwagentError):
        restore(tmp_path, ck)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_safety.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'hwagent.safety'`

- [ ] **Step 3: Implement the safety layer**

```python
# hwagent/safety.py
"""Checkpoint / atomic apply / restore (design §5.4)."""
from __future__ import annotations

import json
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .errors import HwagentError
from .fsutil import atomic_write_text, sha256_file, tree_hashes


def _stamp(label: str) -> str:
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in label)[:40]
    return f"{ts}-{safe}"


def checkpoint(project_root: str | Path, label: str = "manual") -> Path:
    root = Path(project_root)
    ck = root / "checkpoints" / _stamp(label)
    if ck.exists():
        ck = root / "checkpoints" / f"{_stamp(label)}-{uuid.uuid4().hex[:6]}"
    ck.mkdir(parents=True)
    for f in sorted(root.rglob("*")):
        if not f.is_file():
            continue
        rel = f.relative_to(root).as_posix()
        if rel.startswith("checkpoints/"):
            continue
        dst = ck / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dst)
    manifest = {"label": label,
                "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "files": tree_hashes(ck)}
    atomic_write_text(ck / "manifest.json",
                      json.dumps(manifest, ensure_ascii=False, indent=2))
    return ck


def apply_files(project_root: str | Path, files: dict[str, str | bytes],
                label: str = "apply", validator=None) -> Path:
    root = Path(project_root)
    ck = checkpoint(root, label)
    staging = root / f".staging-{uuid.uuid4().hex[:8]}"
    try:
        for rel, data in files.items():
            target = staging / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(data, bytes):
                target.write_bytes(data)
            else:
                target.write_text(data, encoding="utf-8")
        if validator is not None:
            validator(staging)
        for rel in files:
            src = staging / rel
            dst = root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            src.replace(dst)
    except BaseException:
        restore(root, ck)
        raise
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return ck


def restore(project_root: str | Path, checkpoint_path: str | Path) -> dict:
    root = Path(project_root)
    ck = Path(checkpoint_path)
    manifest_path = ck / "manifest.json"
    if not manifest_path.exists():
        raise HwagentError(f"{ck} 缺少 manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for rel, expected in manifest["files"].items():
        p = ck / rel
        if not p.exists() or sha256_file(p) != expected:
            raise HwagentError(f"checkpoint 已损坏: {rel}")
    restored = []
    for rel in manifest["files"]:
        src = ck / rel
        dst = root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        restored.append(rel)
    log = {"restored_from": str(ck),
           "restored_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "files": restored}
    atomic_write_text(root / "restore.json",
                      json.dumps(log, ensure_ascii=False, indent=2))
    return log
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_safety.py -v`
Expected: 5 passed

- [ ] **Step 5: Commit**

```bash
git add hwagent/safety.py tests/test_safety.py
git commit -m "feat(safety): checkpoints, atomic apply, verified restore"
```

---

### Task 10: Verify loop + deterministic repairs + metrics

**Files:**
- Create: `hwagent/verify/__init__.py`
- Create: `hwagent/verify/repairs.py`
- Create: `hwagent/verify/loop.py`
- Test: `tests/test_verify.py`

**Interfaces:**
- Consumes: `Project`, `Catalog`, `build_ledger`, `check_path`, `validate_consistency`, `safety.apply_files`
- Produces: `CheckResult`; `VerifyResult(passed, complete, rounds, checks, findings, repairs, metrics, unverified)`; `VerifyResult.to_dict()`; `verify_project(project, rules_paths, catalog, selection=None, adapter=None, max_rounds=3) -> VerifyResult`; `selection_from_board(board_doc, catalog) -> Selection`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_verify.py
import json
from pathlib import Path

import yaml

from hwagent.circuits import build as build_circuit
from hwagent.knowledge import loader
from hwagent.ledger import build_ledger
from hwagent.netlist import build as build_netlist
from hwagent.parts.catalog import Catalog
from hwagent.parts.selector import select
from hwagent.planner.rules_fallback import plan
from hwagent.project import Project
from hwagent.safety import apply_files
from hwagent.verify.loop import verify_project

ROOT = Path(__file__).resolve().parents[1]
CAT_PATH = ROOT / "hardware-knowledge/parts/catalog.json"
CAT = Catalog.load(CAT_PATH)
RULES = ROOT / "hardware-knowledge/interfaces"


def _fresh_project(tmp_path):
    """Build a project directly; Task 10 must not depend on Task 11's pipeline."""
    p = Project.create(tmp_path / "p", "p", "555")
    spec = plan("5V USB 555 呼吸灯，板子 30x20mm，成本 10 元")
    design = build_circuit(spec["design"]["circuit"], spec)
    sel = select(design.parts, CAT)
    built = build_netlist(spec, design, sel, CAT)
    ledger = build_ledger(spec, built.board_doc)
    loader.validate_doc(spec, "spec")
    loader.validate_doc(built.board_doc, "board-model")
    loader.validate_doc(ledger, "ledger")
    apply_files(p.root, {
        "requirements.yaml": yaml.safe_dump(spec, allow_unicode=True, sort_keys=False),
        "board.yaml": yaml.safe_dump(built.board_doc, allow_unicode=True,
                                     sort_keys=False),
        "constraints.yaml": yaml.safe_dump(ledger, allow_unicode=True,
                                           sort_keys=False),
        "netlist.json": json.dumps(built.netlist_doc, ensure_ascii=False, indent=2),
    }, "test-fixture")
    return p


def test_verify_555_passes_and_reports_eda_unverified(tmp_path):
    p = _fresh_project(tmp_path)
    result = verify_project(p, [str(RULES)], CAT)
    assert result.passed is True
    assert result.complete is False
    assert any("ERC" in u or "EDA" in u for u in result.unverified)
    assert result.metrics["cost_cny"] > 0
    assert result.metrics["area_mm2"] == 600


def test_verify_detects_missing_decoupling_and_repairs(tmp_path):
    p = _fresh_project(tmp_path)
    board = p.read_doc("board")
    board["peripherals"] = [x for x in board["peripherals"]
                            if x.get("kind") != "decoupling"]
    p.write_doc("board", board)
    result = verify_project(p, [str(RULES)], CAT)
    assert result.passed is True
    assert any(r["kind"] == "add_decoupling" for r in result.repairs)
    assert len([x for x in p.read_doc("board")["peripherals"]
                if x.get("kind") == "decoupling"]) == 1


def test_verify_reports_failure_when_unfixable(tmp_path):
    p = _fresh_project(tmp_path)
    board = p.read_doc("board")
    board["nets"]["+5V"].append("U9.1")   # unknown ref
    p.write_doc("board", board)
    result = verify_project(p, [str(RULES)], CAT, max_rounds=3)
    assert result.passed is False
    assert result.rounds == 1  # no repair exists; report the actual attempt count
    assert any(c.status == "fail" for c in result.checks)


def test_verify_never_claims_pass_with_locked_violation(tmp_path):
    p = _fresh_project(tmp_path)
    ledger = p.read_doc("constraints")
    for c in ledger["constraints"]:
        if c["type"] == "board_outline":
            c["value"]["width_mm"] = 999
    p.write_doc("constraints", ledger)
    result = verify_project(p, [str(RULES)], CAT)
    assert result.passed is False
    assert result.complete is False


def test_selection_from_board_roundtrip(tmp_path):
    from hwagent.verify.loop import selection_from_board
    p = _fresh_project(tmp_path)
    sel = selection_from_board(p.read_doc("board"), CAT)
    assert sel.parts["U1"].part["lcsc"] == "C7707"


def test_repair_cost_swaps_to_cheaper_alternative():
    from hwagent.circuits.base import PartReq
    from hwagent.parts.selector import SelectedPart, Selection
    from hwagent.verify.repairs import repair_cost

    expensive = {"key": "exp", "lcsc": "C1000", "kind": "ic",
                 "mpn": "EXP", "package": "SOIC-8", "price_cny": 5.0,
                 "price_source": "estimate"}
    cheap = {"key": "cheap", "lcsc": "C1001", "kind": "ic",
             "mpn": "CHEAP", "package": "SOIC-8", "price_cny": 1.0,
             "price_source": "estimate"}
    sel = Selection({"U1": SelectedPart(PartReq("U1", "exp", "ic"),
                                        expensive, [cheap])})
    out = repair_cost(sel, 1.5)
    assert out is not None
    assert out.parts["U1"].part["lcsc"] == "C1001"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_verify.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'hwagent.verify'`

- [ ] **Step 3: Implement repairs and the verify loop**

```python
# hwagent/verify/__init__.py
"""Closed-loop verification (offline checks; EDA checks arrive in Slice 2B)."""
```

```python
# hwagent/verify/repairs.py
"""Deterministic repair strategies; each returns a new board or None."""
from __future__ import annotations

import copy

from ..parts.selector import Selection, SelectedPart
from ..circuits.base import PartReq


def repair_decoupling(board_doc: dict, findings: list[dict]) -> dict | None:
    needs = {f["scope"] for f in findings
             if f["rule_id"] in ("DEC-001", "DEC-003")}
    if not needs:
        return None
    caps = [ref for ref, inst in board_doc["instances"].items()
            if inst.get("kind") == "cap"
            and "100n" in str(inst.get("value", "")).lower()]
    if not caps:
        return None
    board = copy.deepcopy(board_doc)
    used = {p.get("for") for p in board.get("peripherals", [])
            if p.get("kind") == "decoupling"}
    target = caps[0]
    for ic in sorted(needs - used):
        board.setdefault("peripherals", []).append({
            "kind": "decoupling", "for": ic, "value": "100nF",
            "net": "+5V", "distance_mm": 2.0, "source_ref": target})
        used.add(ic)
    return board


def repair_cost(selection: Selection, limit_cny: float) -> Selection | None:
    """Swap the most expensive part to a cheaper same-kind alternative."""
    changed = False
    new_parts = dict(selection.parts)
    for ref, sel in sorted(selection.parts.items(),
                           key=lambda kv: -kv[1].part.get("price_cny", 0)):
        current = sel.part.get("price_cny", 0)
        cheaper = [a for a in sel.alternatives
                   if a.get("price_cny") is not None
                   and a["price_cny"] < current]
        if cheaper:
            best = sorted(cheaper, key=lambda p: (p["price_cny"], p["lcsc"]))[0]
            new_parts[ref] = SelectedPart(sel.req, best, sel.alternatives)
            changed = True
            if sum(s.part["price_cny"] for s in new_parts.values()) <= limit_cny:
                break
    return Selection(new_parts, selection.warnings) if changed else None
```

```python
# hwagent/verify/loop.py
"""≤3-round verify loop. Never reports a pass for an unexecuted check."""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from ..circuits.base import PartReq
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
        part = catalog.by_lcsc(lcsc) if lcsc else None
        if part is None:
            continue
        req = PartReq(ref=ref, key=part["key"], kind=inst.get("kind", part["kind"]),
                      value=inst.get("value"), role=inst.get("role"))
        others = [catalog.get(k) for k in part.get("alternatives", [])]
        parts[ref] = SelectedPart(req, part, others)
    return Selection(parts, [])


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
        status = "pass" if check["summary"]["pass"] else "fail"
        checks.append(CheckResult("interface_check", status,
                                  [f["rule_id"] for f in findings]))
    except Exception as e:  # noqa: BLE001
        checks.append(CheckResult("interface_check", "fail", [str(e)]))

    errors = validate_consistency(board, catalog)
    checks.append(CheckResult("netlist_consistency",
                              "pass" if not errors else "fail", errors))
    return checks, findings


def verify_project(project: Project, rules_paths, catalog: Catalog,
                   selection: Selection | None = None,
                   adapter=None, max_rounds: int = 3) -> VerifyResult:
    repairs: list[dict] = []
    unverified = ["ERC (嘉立创EDA)", "DRC (嘉立创EDA)",
                  "DFM (嘉立创EDA)", "Gerber/BOM 导出 (嘉立创EDA)"]
    last_checks: list[CheckResult] = []
    last_findings: list[dict] = []
    last_metrics: dict = {}
    selection = selection or selection_from_board(project.read_doc("board"), catalog)

    for round_no in range(1, max_rounds + 1):
        checks, findings = _run_checks(project, rules_paths, catalog,
                                       selection, adapter)
        board = project.read_doc("board")
        metrics = _metrics(board, selection)
        limit = None
        for c in project.read_doc("constraints").get("constraints", []):
            if c.get("type") == "cost_limit":
                limit = float((c.get("value") or {}).get("cny"))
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
            board_outline = (board.get("board") or {}).get("outline") or {}
            for c in locked_constraints(ledger):
                if c["type"] == "board_outline":
                    v = c["value"]
                    if (float(v.get("width_mm")) != float(board_outline.get("width_mm"))
                            or float(v.get("height_mm")) != float(board_outline.get("height_mm"))):
                        checks.append(CheckResult("locked_constraints", "fail",
                                                  [f"board_outline 被修改: {board_outline}"]))
                        break
            else:
                checks.append(CheckResult("locked_constraints", "pass"))
        except Exception as e:  # noqa: BLE001
            checks.append(CheckResult("locked_constraints", "fail", [str(e)]))

        last_checks, last_findings, last_metrics = checks, findings, metrics
        if not any(c.status == "fail" for c in checks):
            return VerifyResult(True, False, round_no, checks, findings,
                                repairs, metrics, unverified)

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
                selection = new_sel
                repairs.append({"kind": "swap_part", "round": round_no,
                                "new_cost": selection.total_cost_cny()})
                continue
        break

    return VerifyResult(False, False, round_no, last_checks, last_findings,
                        repairs, last_metrics, unverified)
```

- [ ] **Step 4: Run tests to verify they pass**

`tests/test_verify.py` imports `hwagent.pipeline.create`, which is implemented in Task 11. Run Task 11 first, then this test. To keep TDD ordering honest, run only the repair unit tests first, then the full module after Task 11:

Run: `python -m pytest tests/test_verify.py -v`
Expected after Task 11: 6 passed

- [ ] **Step 5: Commit**

```bash
git add hwagent/verify tests/test_verify.py
git commit -m "feat(verify): offline closed loop with deterministic repairs"
```

---

### Task 11: HTML report + `new` pipeline + CLI wiring

**Files:**
- Modify: `hwagent/config.py` (honor `HWAGENT_CONFIG`)
- Create: `hwagent/report/__init__.py`
- Create: `hwagent/report/html.py`
- Create: `hwagent/pipeline.py`
- Modify: `hwagent/cli.py`
- Test: `tests/test_report.py`
- Test: `tests/test_cli_new.py`

**Interfaces:**
- Consumes: all previous tasks
- Produces: `render_report(...) -> str`; `pipeline.create(prompt, out_dir, cfg, adapter=None) -> NewResult`; `NewResult.project`, `.verify`, `.selection`, `.report_path`, `.summary()`; CLI commands `new`, `status`, `board`, `verify`, `restore`, `parts`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_report.py
from hwagent.report.html import render_report


def test_report_contains_required_sections(tmp_path):
    html = render_report(
        title="测试板",
        verify={"passed": True, "complete": False, "rounds": 1,
                "checks": [{"name": "schema", "status": "pass", "details": []}],
                "findings": [], "repairs": [],
                "metrics": {"cost_cny": 3.0, "area_mm2": 600},
                "unverified": ["ERC (嘉立创EDA)"]},
        board={"board": {"name": "test", "outline": {"width_mm": 30, "height_mm": 20}},
               "instances": {"U1": {"lcsc": "C7707", "mpn": "TLC555QDRG4"}},
               "nets": {"+5V": ["U1.8", "J1.A4B9"]}},
        ledger={"constraints": []},
        bom=[{"ref": "U1", "lcsc": "C7707", "mpn": "TLC555QDRG4",
              "qty": 1, "price_cny": 1.6, "price_source": "estimate"}],
        assumptions=[{"id": "A1", "text": "<script>alert(1)</script>",
                      "impact": "x", "needs_user": True}],
    )
    assert "验证结果矩阵" in html
    assert "假设清单" in html
    assert "未验证项" in html
    assert "C7707" in html
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html
    assert "未执行" in html
```

```python
# tests/test_cli_new.py
import json

from hwagent import cli


def test_new_json(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("HWAGENT_CONFIG", str(tmp_path / "none.yaml"))
    rc = cli.main(["new", "5V USB 555 呼吸灯，板子 30x20mm，成本 10 元",
                   "-o", str(tmp_path / "p1"), "--json"])
    out = json.loads(capsys.readouterr().out)
    assert rc == 0
    assert out["command"] == "new"
    assert out["project"]["instances"] == 14
    assert out["verify"]["passed"] is True
    assert out["verify"]["complete"] is False
    assert (tmp_path / "p1" / "board.yaml").exists()
    assert (tmp_path / "p1" / "report.html").exists()


def test_status_and_board(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("HWAGENT_CONFIG", str(tmp_path / "none.yaml"))
    cli.main(["new", "555 呼吸灯", "-o", str(tmp_path / "p1")])
    capsys.readouterr()
    assert cli.main(["status", str(tmp_path / "p1"), "--json"]) == 0
    s = json.loads(capsys.readouterr().out)
    assert s["has_board"] is True
    assert cli.main(["board", str(tmp_path / "p1"), "--json"]) == 0
    b = json.loads(capsys.readouterr().out)
    assert b["instances"] == 14


def test_parts_json(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("HWAGENT_CONFIG", str(tmp_path / "none.yaml"))
    assert cli.main(["parts", "--lcsc", "C2977777", "--json"]) == 0
    d = json.loads(capsys.readouterr().out)
    assert d["part"]["mpn"] == "CH340N"
    assert d["part"]["price_source"] == "estimate"


def test_restore_command(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("HWAGENT_CONFIG", str(tmp_path / "none.yaml"))
    cli.main(["new", "555 呼吸灯", "-o", str(tmp_path / "p1")])
    capsys.readouterr()
    from hwagent.safety import checkpoint
    ck = checkpoint(tmp_path / "p1", "manual")
    (tmp_path / "p1" / "board.yaml").write_text("broken: true\n")
    assert cli.main(["restore", str(tmp_path / "p1"), "--to", str(ck), "--json"]) == 0
    assert "instances" in (tmp_path / "p1" / "board.yaml").read_text()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_report.py tests/test_cli_new.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'hwagent.report'`

- [ ] **Step 3: Implement report, pipeline, and CLI**

```python
# hwagent/config.py  (change path resolution)
# Replace the first lines of load_config:
def load_config(path: str | Path | None = None) -> Config:
    env_path = os.environ.get("HWAGENT_CONFIG")
    path = Path(path) if path else (Path(env_path) if env_path else DEFAULT_CONFIG_PATH)
```

```python
# hwagent/report/__init__.py
"""Self-contained HTML review package."""
```

```python
# hwagent/report/html.py
"""Static HTML report (design §5.5 review package)."""
from __future__ import annotations

import html
from datetime import datetime, timezone


def _e(x) -> str:
    return html.escape(str(x), quote=True)


def _status_cn(status: str) -> str:
    return {"pass": "通过", "fail": "失败", "unverified": "未执行"}.get(status, status)


def render_report(title: str, verify: dict, board: dict, ledger: dict,
                  bom: list[dict], assumptions: list[dict],
                  rule_stats: dict | None = None) -> str:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    checks = verify.get("checks") or []
    unverified = verify.get("unverified") or []
    findings = verify.get("findings") or []
    repairs = verify.get("repairs") or []
    metrics = verify.get("metrics") or {}
    rule_stats = rule_stats or {}

    check_rows = "\n".join(
        f"<tr><td>{_e(c['name'])}</td><td class='{_e(c['status'])}'>"
        f"{_e(_status_cn(c['status']))}</td><td>{_e('; '.join(map(str, c.get('details', []))))}</td></tr>"
        for c in checks)
    finding_rows = "\n".join(
        f"<tr><td>{_e(f.get('rule_id'))}</td><td>{_e(f.get('severity'))}</td>"
        f"<td>{_e(f.get('scope'))}</td><td>{_e(f.get('explanation'))}</td>"
        f"<td>{_e(f.get('evidence', {}).get('level'))}</td></tr>"
        for f in findings) or "<tr><td colspan='5'>无</td></tr>"
    bom_rows = "\n".join(
        f"<tr><td>{_e(b['ref'])}</td><td>{_e(b['lcsc'])}</td><td>{_e(b['mpn'])}</td>"
        f"<td>{_e(b['qty'])}</td><td>{_e(b['price_cny'])}</td>"
        f"<td>{_e(b['price_source'])}</td></tr>" for b in bom)
    assumption_rows = "\n".join(
        f"<tr><td>{_e(a.get('id'))}</td><td>{_e(a.get('text'))}</td>"
        f"<td>{_e(a.get('impact'))}</td><td>{_e(a.get('needs_user'))}</td></tr>"
        for a in assumptions) or "<tr><td colspan='4'>无</td></tr>"
    locked_rows = "\n".join(
        f"<tr><td>{_e(c.get('id'))}</td><td>{_e(c.get('type'))}</td>"
        f"<td>{_e(c.get('value'))}</td></tr>"
        for c in (ledger.get("constraints") or []) if c.get("locked")) \
        or "<tr><td colspan='3'>无</td></tr>"
    repair_rows = "\n".join(
        f"<tr><td>{_e(r.get('kind'))}</td><td>{_e(r.get('round'))}</td></tr>"
        for r in repairs) or "<tr><td colspan='2'>无</td></tr>"
    unverified_rows = "\n".join(f"<li>{_e(u)}</li>" for u in unverified) \
        or "<li>无</li>"

    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>{_e(title)} · hwagent 评审包</title>
<style>
body{{font-family:system-ui,-apple-system,"PingFang SC",sans-serif;margin:2rem;color:#111}}
h1{{font-size:1.5rem}} h2{{margin-top:2rem;border-bottom:1px solid #ddd}}
table{{border-collapse:collapse;width:100%;margin:.5rem 0}}
th,td{{border:1px solid #ddd;padding:.35rem .5rem;text-align:left;vertical-align:top}}
th{{background:#f5f5f5}} .pass{{color:#0a7a2f;font-weight:600}}
.fail{{color:#b00020;font-weight:600}} .unverified{{color:#8a6d00}}
code{{background:#f5f5f5;padding:.1rem .25rem}}
</style></head><body>
<h1>{_e(title)}</h1>
<p>生成时间：{_e(now)}　状态：<b class="{'pass' if verify.get('passed') else 'fail'}">
{'通过' if verify.get('passed') else '未通过'}</b>　完整度：
{'全部执行' if verify.get('complete') else '存在未执行项'}</p>
<h2>验证结果矩阵</h2>
<table><tr><th>检查项</th><th>状态</th><th>详情</th></tr>{check_rows}</table>
<h2>未验证项</h2><ul>{unverified_rows}</ul>
<p class="unverified">本切片不驱动嘉立创EDA；ERC/DRC/DFM 与制造文件导出由 Slice 2B 执行。</p>
<h2>接口规则发现</h2>
<table><tr><th>规则</th><th>级别</th><th>范围</th><th>说明</th><th>证据等级</th></tr>{finding_rows}</table>
<h2>修复记录</h2>
<table><tr><th>修复</th><th>轮次</th></tr>{repair_rows}</table>
<h2>假设清单</h2>
<table><tr><th>ID</th><th>假设</th><th>影响</th><th>需用户确认</th></tr>{assumption_rows}</table>
<h2>锁定约束</h2>
<table><tr><th>ID</th><th>类型</th><th>值</th></tr>{locked_rows}</table>
<h2>BOM（{len(bom)} 项）</h2>
<table><tr><th>位号</th><th>LCSC</th><th>型号</th><th>数量</th><th>单价</th><th>价格来源</th></tr>{bom_rows}</table>
<p>成本合计：{_e(metrics.get('cost_cny', '未知'))} 元；板面积：
{_e(metrics.get('area_mm2', '未知'))} mm²；规则统计：{_e(rule_stats)}</p>
<h2>已知限制</h2>
<ul>
<li>价格来源为 estimate 的料号为估算值，下单前需在线复核。</li>
<li>本报告不替代 ERC/DRC/DFM；未执行项不得视为通过。</li>
<li>生成固件/行业模板不在本切片范围。</li>
</ul>
</body></html>
"""
```

```python
# hwagent/pipeline.py
"""`hwagent new` orchestration (offline deterministic core)."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import yaml

from .circuits import build as build_circuit
from .config import Config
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

    outcome = plan(prompt, cfg, catalog_lcsc={p["lcsc"] for p in catalog.entries.values()}, rules=rules)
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
    result = verify_project(project, [cfg.rules_dir], catalog, selection=selection)
    project.write_json("verify.json", result.to_dict())
    report = render_report(
        title=f"{project.root.name} · hwagent",
        verify=result.to_dict(),
        board=built.board_doc,
        ledger=ledger,
        bom=selection.bom(),
        assumptions=built.board_doc.get("assumptions", []),
        rule_stats={"loaded": len(rules),
                    "executable": len(loader.executable_rules(rules))},
    )
    report_path = project.path("report")
    report_path.write_text(report, encoding="utf-8")
    return NewResult(project=project, verify=result,
                     selection=selection, report_path=report_path)
```

```python
# hwagent/cli.py  (replace build_parser + handlers for the new verbs)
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
from .knowledge import loader, rag
from .knowledge.defense import validate_proposal
from .knowledge.interface_check import check_path
from .parts.catalog import Catalog
from .pipeline import create
from .project import Project
from .safety import restore
from .verify.loop import verify_project

STUB_COMMANDS = ["revise", "export", "sim", "review", "eval", "fw", "app"]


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

    s = sub.add_parser("status", help="查看工程状态")
    s.add_argument("project")
    s.add_argument("--json", action="store_true")

    b = sub.add_parser("board", help="查看板级语义模型")
    b.add_argument("project")
    b.add_argument("--json", action="store_true")

    v = sub.add_parser("verify", help="闭环复验（离线检查）")
    v.add_argument("project")
    v.add_argument("--json", action="store_true")
    v.add_argument("--rules", action="append", default=None)
    v.add_argument("--catalog", default=None)

    r = sub.add_parser("restore", help="回滚到 checkpoint")
    r.add_argument("project")
    r.add_argument("--to", required=True)
    r.add_argument("--json", action="store_true")

    pt = sub.add_parser("parts", help="器件目录查询（无会话时只读缓存/目录）")
    pt.add_argument("query", nargs="?", default=None)
    pt.add_argument("--lcsc", default=None)
    pt.add_argument("--catalog", default=None)
    pt.add_argument("--json", action="store_true")

    for name in ("validate", "rules", "check", "learn", "search"):
        if name == "validate":
            x = sub.add_parser(name)
            x.add_argument("paths", nargs="+")
            x.add_argument("--kind", default="auto",
                           choices=["auto", "knowledge", "rule", "spec",
                                    "board", "ledger", "proposal"])
            x.add_argument("--rules", nargs="+", default=None)
            x.add_argument("--board", default=None)
            x.add_argument("--json", action="store_true")
            x.add_argument("--strict", action="store_true")
        elif name == "rules":
            x = sub.add_parser(name)
            x.add_argument("--rules", nargs="+",
                           default=["hardware-knowledge/interfaces"])
            x.add_argument("--group", default=None)
            x.add_argument("--executable", action="store_true")
            x.add_argument("--json", action="store_true")
        elif name == "check":
            x = sub.add_parser(name)
            x.add_argument("board")
            x.add_argument("--rules", nargs="+",
                           default=["hardware-knowledge/interfaces"])
            x.add_argument("--json", action="store_true")
            x.add_argument("--strict", action="store_true")
            x.add_argument("--fail-on", default="error",
                           choices=["error", "warning", "info"])
        elif name == "learn":
            x = sub.add_parser(name)
            x.add_argument("sources", nargs="*")
            x.add_argument("--batch", default=None)
            x.add_argument("--store", default="knowledge_rag_store")
            x.add_argument("--json", action="store_true")
            x.add_argument("--status", action="store_true")
        elif name == "search":
            x = sub.add_parser(name)
            x.add_argument("query")
            x.add_argument("--store", default="knowledge_rag_store")
            x.add_argument("--top", type=int, default=5)
            x.add_argument("--json", action="store_true")

    for name in STUB_COMMANDS:
        sp = sub.add_parser(name, help="(not available in this slice)")
        sp.add_argument("rest", nargs=argparse.REMAINDER)
    return p


# Reuse the slice-1 implementations of validate/rules/check/learn/search by importing
# them from the original module is not possible after this rewrite, so keep thin
# delegators to functions defined below (copy the bodies from the previous cli.py).
def _emit(payload, as_json, human_fn):
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        human_fn(payload)


def _print_table(title, columns, rows):
    try:
        from rich.console import Console
        from rich.table import Table
    except Exception:
        table = [columns] + rows
        widths = [max(len(str(r[i])) for r in table) for i in range(len(columns))]
        for row in table:
            print("  ".join(str(c).ljust(w) for c, w in zip(row, widths)))
        return
    t = Table(title=title)
    for c in columns:
        t.add_column(c, overflow="fold")
    for r in rows:
        t.add_row(*[str(x) for x in r])
    Console().print(t)


def cmd_new(args) -> int:
    cfg = load_config()
    if args.catalog:
        cfg = type(cfg)(**{**cfg.__dict__, "parts_catalog": args.catalog})
    if args.rules:
        cfg = type(cfg)(**{**cfg.__dict__, "rules_dir": args.rules[-1]})
    if args.no_llm:
        cfg = type(cfg)(base_url=None, api_key=None, model=cfg.model,
                        rules_dir=cfg.rules_dir, parts_catalog=cfg.parts_catalog)
    res = create(args.prompt, args.out, cfg)
    payload = res.summary()

    def human(p):
        print(f"工程: {p['project']['root']}")
        print(f"器件: {p['project']['instances']}  网络: {p['project']['nets']}  "
              f"锁定约束: {p['project']['locked_constraints']}")
        print(f"验证: {'通过' if p['verify']['passed'] else '未通过'}  "
              f"完整: {p['verify']['complete']}  轮次: {p['verify']['rounds']}")
        for c in p["verify"]["checks"]:
            print(f"  {c['status']:10s} {c['name']}")
        print(f"报告: {p['report']}")

    _emit(payload, args.json, human)
    return 0 if res.verify.passed else 1


def cmd_status(args) -> int:
    s = Project.load(args.project).status()
    _emit(s, args.json, lambda p: print(json.dumps(p, ensure_ascii=False, indent=2)))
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
    result = verify_project(project, rules, catalog)
    project.write_json("verify.json", result.to_dict())
    board = project.read_doc("board")
    ledger = project.read_doc("constraints")
    selection = selection_from_board(board, catalog)
    html = render_report(title=f"{project.name} · hwagent",
                         verify=result.to_dict(), board=board, ledger=ledger,
                         bom=selection.bom(),
                         assumptions=board.get("assumptions", []))
    project.path("report").write_text(html, encoding="utf-8")
    _emit(result.to_dict(), args.json,
          lambda p: print(json.dumps(p, ensure_ascii=False, indent=2)))
    return 0 if result.passed else 1


def cmd_restore(args) -> int:
    log = restore(args.project, args.to)
    _emit({"command": "restore", **log}, args.json,
          lambda p: print(f"已回滚 {len(p['files'])} 个文件"))
    return 0


def cmd_parts(args) -> int:
    cfg = load_config()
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
```

> **Important:** the slice-1 commands `validate`/`rules`/`check`/`learn`/`search` are still in the parser but their handler bodies were removed in the replacement above. Copy the exact `cmd_validate`, `_validate_proposals`, `cmd_rules`, `cmd_check`, `cmd_learn`, `cmd_search` functions from the pre-task `hwagent/cli.py` (they are unchanged and depend only on `loader`, `rag`, `validate_proposal`, `check_path`) into the new file, and add them to `HANDLERS`. This keeps the existing CLI contract tests green.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_report.py tests/test_cli_new.py tests/test_cli.py tests/test_verify.py -v`
Expected: report 1 passed, cli_new 4 passed, cli 8 passed, verify 6 passed

- [ ] **Step 5: Commit**

```bash
git add hwagent/config.py hwagent/report hwagent/pipeline.py hwagent/cli.py tests/test_report.py tests/test_cli_new.py
git commit -m "feat(pipeline): new/status/board/verify/restore/parts + HTML report"
```

---

### Task 12: Incremental revision for case ② (RGB + stop/start button)

**Files:**
- Create: `hwagent/revise.py`
- Modify: `hwagent/cli.py` (wire `revise`)
- Test: `tests/test_revise.py`

**Interfaces:**
- Consumes: `Project`, `Catalog`, `safety.apply_files`, `verify_project`, `render_report`
- Produces: `parse_delta(prompt) -> set[str]`; `revise(project, prompt, cfg) -> ReviseResult`; `ReviseResult.verify`, `.changes`, `.project`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_revise.py
from pathlib import Path

from hwagent.config import Config
from hwagent.pipeline import create
from hwagent.revise import parse_delta, revise

ROOT = Path(__file__).resolve().parents[1]
CFG = Config(parts_catalog=str(ROOT / "hardware-knowledge/parts/catalog.json"),
             rules_dir=str(ROOT / "hardware-knowledge/interfaces"))


def test_parse_delta():
    assert parse_delta("LED换成RGB三色，并增加停止/启动按键") == {"rgb", "button"}
    assert parse_delta("加一个按键") == {"button"}


def test_revise_adds_parts_and_keeps_locked_outline(tmp_path):
    res = create("5V USB 555 呼吸灯，板子 30x20mm，成本 10 元",
                 tmp_path / "p1", CFG)
    board_before = res.project.read_doc("board")
    out = revise(res.project, "LED换成RGB三色，并增加停止/启动按键", CFG)
    assert out.verify.passed is True
    board_after = res.project.read_doc("board")
    assert board_after["board"]["outline"] == board_before["board"]["outline"]
    assert {"D2", "R10", "R11", "R12", "SW2", "R13"} <= set(board_after["instances"])
    assert board_after["nets"]["CAP"] == board_before["nets"]["CAP"]
    assert "RESET" in board_after["nets"]
    assert any(c["kind"] == "add_rgb" for c in out.changes)
    assert any(c["kind"] == "add_button" for c in out.changes)


def test_revise_rejects_unsupported_delta(tmp_path):
    res = create("555 呼吸灯", tmp_path / "p1", CFG)
    import pytest
    from hwagent.errors import UnsupportedRequest
    with pytest.raises(UnsupportedRequest):
        revise(res.project, "把板框改成 40x30", CFG)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_revise.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'hwagent.revise'`

- [ ] **Step 3: Implement revision**

```python
# hwagent/revise.py
"""Supported incremental edits for case ②; locked constraints stay untouched."""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .config import Config
from .errors import UnsupportedRequest
from .knowledge import loader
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
    catalog = Catalog.load(cfg.parts_catalog)
    rules = loader.load_rules([cfg.rules_dir])

    board = copy.deepcopy(project.read_doc("board"))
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
    from .netlist import to_protel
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
        "netlist.json": __import__("json").dumps(netlist, ensure_ascii=False, indent=2),
        "netlist.protel": to_protel(netlist),
    }, "revise", validator=_validate)

    result = verify_project(project, [cfg.rules_dir], catalog, selection=selection)
    project.write_json("verify.json", result.to_dict())
    report = render_report(
        title=f"{project.name} · 修订后",
        verify=result.to_dict(), board=board, ledger=ledger,
        bom=selection.bom(), assumptions=board.get("assumptions", []))
    project.path("report").write_text(report, encoding="utf-8")
    return ReviseResult(project=project, verify=result, changes=changes)
```

```python
# hwagent/cli.py  additions

# 1) Remove "revise" from STUB_COMMANDS:
STUB_COMMANDS = ["export", "sim", "review", "eval", "fw", "app"]

# 2) Add this parser block in build_parser() before the STUB_COMMANDS loop:
def _add_revise_parser(sub):
    rv = sub.add_parser("revise", help="增量改版（案例②）")
    rv.add_argument("project")
    rv.add_argument("prompt")
    rv.add_argument("--json", action="store_true")
    return rv

# Call `_add_revise_parser(sub)` right after the `parts` parser is added.

# 3) Add the handler and register it in HANDLERS:
def cmd_revise(args) -> int:
    from .revise import revise
    project = Project.load(args.project)
    res = revise(project, args.prompt, load_config())
    _emit(res.summary(), args.json,
          lambda p: print(f"修订完成: {'通过' if p['verify']['passed'] else '未通过'}"))
    return 0 if res.verify.passed else 1

HANDLERS["revise"] = cmd_revise
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_revise.py -v`
Expected: 3 passed

- [ ] **Step 5: Commit**

```bash
git add hwagent/revise.py hwagent/cli.py tests/test_revise.py
git commit -m "feat(revise): case-2 RGB + stop/start button with locked outline preserved"
```

---

### Task 13: Offline acceptance tests, README slice notes, and full regression

**Files:**
- Create: `tests/test_cases_offline.py`
- Modify: `README.md`
- Test: full suite

**Interfaces:**
- Consumes: CLI, pipeline, revise
- Produces: runnable acceptance evidence for cases ①②③ (offline part) and documented honest limits.

- [ ] **Step 1: Write the acceptance tests**

```python
# tests/test_cases_offline.py
import json
from pathlib import Path

from hwagent import cli

ROOT = Path(__file__).resolve().parents[1]


def _run(args, capsys, monkeypatch, tmp_path):
    monkeypatch.setenv("HWAGENT_CONFIG", str(tmp_path / "none.yaml"))
    rc = cli.main(args)
    out = capsys.readouterr().out
    return rc, (json.loads(out) if out.strip().startswith("{") else out)


def test_case1_555(tmp_path, capsys, monkeypatch):
    rc, out = _run(["new",
                    "设计一个5V USB供电的555 LED呼吸灯，成本不超过10元，板子不大于30x20mm",
                    "-o", str(tmp_path / "blink1"), "--json"],
                   capsys, monkeypatch, tmp_path)
    assert rc == 0
    assert out["project"]["instances"] == 14
    assert out["verify"]["metrics"]["cost_cny"] <= 10
    assert out["verify"]["metrics"]["area_mm2"] == 600
    assert out["verify"]["complete"] is False
    assert (tmp_path / "blink1" / "report.html").exists()


def test_case2_revise(tmp_path, capsys, monkeypatch):
    _run(["new", "555 呼吸灯", "-o", str(tmp_path / "blink1")],
         capsys, monkeypatch, tmp_path)
    rc, out = _run(["revise", str(tmp_path / "blink1"),
                    "LED换成RGB三色，并增加停止/启动按键", "--json"],
                   capsys, monkeypatch, tmp_path)
    assert rc == 0
    assert out["verify"]["passed"] is True
    assert {c["kind"] for c in out["changes"]} == {"add_rgb", "add_button"}


def test_case3_ch340n(tmp_path, capsys, monkeypatch):
    rc, out = _run(["new",
                    "USB Type-C转串口模块，用CH340N，带电源指示灯和TX/RX指示灯",
                    "-o", str(tmp_path / "u2s1"), "--json"],
                   capsys, monkeypatch, tmp_path)
    assert rc == 0
    assert out["project"]["instances"] == 13
    assert out["verify"]["passed"] is True
    assert any("ERC" in u for u in out["verify"]["unverified"])
```

- [ ] **Step 2: Run the full suite to verify everything passes**

Run: `python -m pytest -v`
Expected: all previous slice-1 tests plus the new tests pass; 0 failed

- [ ] **Step 3: Update README with the new slice, evidence, and honest limits**

Add a section after “仓库结构”:

```markdown
## 离线确定性核心（Slice 2A）

```bash
pip install -e .
hwagent new "设计一个5V USB供电的555 LED呼吸灯，成本不超过10元，板子不大于30x20mm" -o projects/blink1
hwagent revise projects/blink1 "LED换成RGB三色，并增加停止/启动按键"
hwagent verify projects/blink1
hwagent parts --lcsc C2977777
hwagent status projects/blink1
hwagent restore projects/blink1 --to projects/blink1/checkpoints/<时间戳>-manual
```

产出：`requirements.yaml` / `board.yaml` / `constraints.yaml` / `netlist.json` /
`parts_cache.json` / `verify.json` / `report.html`。

**本切片边界（如实声明）**：

- 已实现：需求解析（确定性降级 + 可选 LLM 提案）、器件目录与选型、板级语义模型、
  网表与一致性检查、约束台账与锁定、checkpoint/原子写入/回滚、接口规则复验、HTML 评审包、
  案例②增量改版。
- **未实现**：`.eprj3` 工程写入、GUI 原理图/PCB 生成、编辑器 ERC/DRC/DFM、Gerber/BOM 导出。
  这些由 Slice 2B 完成；报告中的对应项显示为“未执行”，不视为通过。
- 价格字段为估算值，报告逐项标注 `price_source`；下单前必须在线复核。
```

- [ ] **Step 4: Commit**

```bash
git add tests/test_cases_offline.py README.md
git commit -m "test(cases): offline acceptance for cases 1-3 + README slice notes"
```

---

## Self-Review

**1. Spec coverage**

| Spec requirement | Task |
|---|---|
| F1 构想→工程（离线部分） | 2, 3, 4, 5, 6, 7, 11 |
| F2 增量改版 + 锁定约束 | 8, 12 |
| F3 闭环复验（离线部分；EDA 留待 2B） | 10 |
| F4 可信知识库证据门禁 | reused from slice 1; enforced in 7/10 |
| F6 约束链（阶段 1 子集） | 8 |
| F8 隐藏案例评估 | not in this slice (follow-up plan) |
| F9 board.yaml 语义模型 | 4, 5, 7 |
| F10 安全写入 | 9 |
| F16 幻觉防御 L1/L2/L3/L4 | 3, 6, 7, 10, 11 |
| §5.1 约束台账 | 8 |
| §5.2 board.yaml | 4, 5, 7 |
| §5.3 增量算法（离线部分） | 12 |
| §5.4 原子提交/回滚 | 9 |
| §5.5 复验循环/报告 | 10, 11 |
| §5.13 六层防御（L1-L4/L6） | 3, 6, 10 |
| §9 CLI new/revise/verify/status/restore/parts | 11, 12 |
| §10.1 案例①②③（离线部分） | 13 |
| §10.2 单元/CLI 契约测试 | all tasks |

**2. Placeholder scan**

- No `TBD`/`TODO`/“implement later”/“similar to Task N” in steps.
- Every code step shows the actual code.
- The only deferred work is explicitly scoped to Slice 2B (EDA/PCB/router) — not a placeholder inside this plan.

**3. Type/name consistency**

- `PartReq(ref, key, kind, value, role)` used consistently in circuits, selector, netlist, revise.
- `Selection.parts[ref].part` dict shape matches `Catalog.entries` values.
- `VerifyResult.to_dict()` keys match `render_report` inputs.
- `Project.write_doc/read_doc/write_json/read_json` used consistently.
- `apply_files(project_root, files, label, validator)` signature matches tests and pipeline.
- `verify_project(project, rules_paths, catalog, selection=..., adapter=..., max_rounds=...)` matches tests.

**4. Known risks called out**

- `create()` in Task 11 depends on `verify` from Task 10; implement Task 10 and 11 together when executing, or run Task 11 before the full `test_verify.py`.
- `hwagent/cli.py` rewrite must preserve the slice-1 handler bodies (called out in Task 11 Step 3).
- Catalog prices are estimates; every report and selection warning says so.

---

## Execution Handoff

Plan complete and saved to `docs/superpowers/plans/2026-12-13-slice2a-deterministic-core.md`.

Two execution options:

1. **Subagent-Driven (recommended)** — fresh subagent per task with review between tasks.
2. **Inline Execution** — execute tasks in this session using superpowers:executing-plans with checkpoints.

Follow-up plans (separate files, not part of this plan):

- **Slice 2B — EDA execution**: `lceda-pro` session adapter, `.eprj3` project create/copy, Source-API schematic writer, Canvas-API PCB writer, 2-layer grid A* router, editor ERC/DRC/DFM, Gerber/BOM/coordinate export, live `lib_query` price refresh.
- **Slice 3 — ESS**: `silicon.yaml`, STM32 BSP/driver/firmware generation, build/static-check/simulation, migration.
- **Slice 4 — E3/S1**: FMUv6X reference + ADIS16470 revision, PX4 board config, structured diff, build verification.
- **Slice 5 — RAG 2/3 + SPICE + eval**: OCR/ASR/Office/VLM diagram pipeline, ngspice sim, hidden-case eval, review feedback loop.


