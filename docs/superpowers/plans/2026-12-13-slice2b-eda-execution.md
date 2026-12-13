# Slice 2B — EDA Execution Layer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn the Slice 2A deterministic core into real, editable 嘉立创EDA `.eprj3` projects: create the project, write the schematic and PCB, place/route, run editor ERC/DRC/DFM, export Gerber/BOM/coordinates/STEP, and support case ② incremental revision.

**Architecture:** A Python `EdaAdapter` drives `lceda-pro` as an external process (`open --path`, `invoke --session --code-file`, `format validate`, `session close`). All geometry and netlist decisions stay in Python; the editor only executes small generated JS snippets and is the judge (ERC/DRC/DFM/exports). A 2-layer grid A* router is primary; the editor autorouter is a recorded fallback when the own router leaves ratlines. Every EDA-dependent test skips explicitly when `lceda-pro` is absent.

**Tech Stack:** Python 3.10+, PyYAML, jsonschema, pytest; 嘉立创EDA专业版 `4.1.126` CLI (`/usr/local/bin/lceda-pro`); no new mandatory Python deps.

## Global Constraints

- Baseline: Slice 2A is merged on `main`; `python -m pytest -q` must stay green (171 tests at plan start).
- Editor version floor: 嘉立创EDA专业版 **≥4.1.70**, measured **4.1.126**.
- Every CLI call must clear `ELECTRON_RUN_AS_NODE` (`env -u ELECTRON_RUN_AS_NODE`); the adapter does this, users never see it.
- `lceda-pro open --path` requires the **`.eprj3` file**, not the project folder. `.eprj3` is a folder project; only copy/delete whole folders, never hand-edit internal files.
- `importChanges` is a headless no-op. PCB components are created via `pcb_PrimitiveComponent.create` and pads get nets via `pcb_PrimitivePad.modify`.
- Manufacturing export requires the PCB document opened and activated first.
- 3D preview screenshots need WebGL and are unavailable headless; STEP is the 3D evidence.
- All board.yaml units are **mm**; all PCB API coordinates are **mil** (`mm_to_mil(1) = 39.3700787`). One conversion module, no ad-hoc conversions.
- Own router is primary; editor autorouter is used only when the own router leaves ratlines, and the report must record `used_editor_fallback: true`.
- Editor verdicts are authoritative: never claim ERC/DRC/DFM pass unless the editor returned it. Unavailable checks stay in `unverified`.
- All EDA tests skip when `lceda-pro` is missing or `HWAGENT_EDA=0`; skipped tests must not be counted as passing verification.
- No GPL/AGPL embedded; no new mandatory dependency; Chinese user-facing strings; UTF-8; JSON `ensure_ascii=False`.
- Checkpoint the project workspace before any EDA mutation; failures and rollbacks must appear in `verify.json`/`report.html`.
- Live-verified pin maps/part UUIDs from Slice 2A remain the source of truth: CH340N C2977777, Type-C C165948, TLC555 C7707, AO3400A C20917, header C2894927, RGB C5162234, tact C2885180, 10k C269742.

---

## File Structure

| Path | Responsibility |
|---|---|
| `hwagent/eda/__init__.py` | exports `EdaAdapter`, `LcedaAdapter`, `EdaError` |
| `hwagent/eda/base.py` | adapter protocol + check result types + `mm_to_mil` |
| `hwagent/eda/lceda.py` | subprocess driver, envelope parsing, session lifecycle, format validate, lib query |
| `hwagent/eda/project.py` | create/open/copy/cleanup `.eprj3`, doc scaffolding |
| `hwagent/eda/parts.py` | live `lib_Device` resolution → `RuntimePart` |
| `hwagent/schgen/layout.py` | deterministic schematic grid |
| `hwagent/schgen/emit.py` | Source-API JS payload |
| `hwagent/schgen/writer.py` | write schematic + `design_map.json` + ERC |
| `hwagent/pcbgen/sizes.py` | package → mil size table |
| `hwagent/pcbgen/placer.py` | edge-anchored deterministic placement |
| `hwagent/pcbgen/emit.py` | Canvas-API JS: outline/components/pads/routes/pour |
| `hwagent/pcbgen/writer.py` | place components, assign pad nets, return pad geometry |
| `hwagent/pcbgen/router.py` | 2-layer grid A* maze router |
| `hwagent/eda/checks.py` | ERC/DRC/DFM/netlist-compare/ratlines |
| `hwagent/eda/export.py` | Gerber/BOM/PnP/STEP/screenshots |
| `hwagent/eda/revise.py` | targeted schematic/PCB patch for case ② |
| `hwagent/pipeline.py` | `new` EDA orchestration + `--offline` degradation |
| `hwagent/verify/loop.py` | add EDA checks, honest `unverified` |
| `hwagent/cli.py` | `new --offline/--no-export`, `export`, `verify` EDA |
| `tests/test_eda_adapter.py` | fake-runner unit tests |
| `tests/test_eda_project.py` | scaffold/copy unit + live skip tests |
| `tests/test_schgen.py` | layout/JS golden + live ERC |
| `tests/test_pcb_placer.py` | placement invariants |
| `tests/test_pcb_writer.py` | live placement/pad-net test |
| `tests/test_router.py` | synthetic + 555 golden routing |
| `tests/test_eda_checks.py` | fake/live verify integration |
| `tests/test_eda_export.py` | live export + offline fallback |
| `tests/test_eda_e2e.py` | cases ①②③ with the editor |

---

### Task 1: EDA adapter core (subprocess, sessions, envelopes)

**Files:**
- Create: `hwagent/eda/__init__.py`
- Create: `hwagent/eda/base.py`
- Create: `hwagent/eda/lceda.py`
- Test: `tests/test_eda_adapter.py`

**Interfaces:**
- Consumes: `hwagent.errors.HwagentError`
- Produces: `EdaError`; `EdaCheckResult`; `EdaAdapter` protocol; `LcedaAdapter(binary="lceda-pro", timeout=120000, runner=None)` with `.available`, `.open(eprj3) -> session`, `.open_bare() -> session`, `.close(session)`, `.invoke(session, js, timeout_ms=120000) -> Any`, `.format_validate(path) -> dict`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_eda_adapter.py
import json
import os

import pytest

from hwagent.eda.base import EdaCheckResult
from hwagent.eda.lceda import LcedaAdapter, _parse_envelope


class FakeRunner:
    def __init__(self, values):
        self.values = list(values)
        self.calls = []

    def __call__(self, args, timeout, env):
        self.calls.append((args, timeout, env))
        return 0, json.dumps({"ok": True, "value": self.values.pop(0)}), ""


def test_parse_envelope_skips_noise():
    out = "warning: noise\n{\"ok\":true,\"value\":42}\n"
    assert _parse_envelope(out)["value"] == 42


def test_open_uses_eprj3_file_and_clean_env(tmp_path, monkeypatch):
    f = tmp_path / "x.eprj3"
    f.write_text("{}")
    runner = FakeRunner([{"sessionId": "s1"}])
    monkeypatch.setenv("ELECTRON_RUN_AS_NODE", "1")
    a = LcedaAdapter(runner=runner)
    assert a.open(f) == "s1"
    args, timeout, env = runner.calls[0]
    assert "--path" in args and str(f) in args
    assert "ELECTRON_RUN_AS_NODE" not in env


def test_invoke_uses_code_file_and_returns_value(tmp_path):
    runner = FakeRunner([{"ok": True, "total": 0}])
    a = LcedaAdapter(runner=runner)
    assert a.invoke("s1", "return 1;") == {"ok": True, "total": 0}
    args, _, _ = runner.calls[0]
    assert "--code-file" in args and "--session" in args


def test_invoke_maps_error_envelope():
    def runner(args, timeout, env):
        return 0, json.dumps({"ok": False, "error": {"code": "INVALID_ARGS",
                                                     "message": "bad"}}), ""

    a = LcedaAdapter(runner=runner)
    with pytest.raises(Exception) as e:
        a.invoke("s1", "return 1;")
    assert "INVALID_ARGS" in str(e.value)


def test_close_is_best_effort():
    def runner(args, timeout, env):
        return 1, "", "boom"

    a = LcedaAdapter(runner=runner)
    a.close("s1")  # no raise


def test_available_checks_binary(monkeypatch):
    monkeypatch.setattr("shutil.which", lambda b: None)
    assert LcedaAdapter().available is False


def test_check_result_status():
    assert EdaCheckResult("x", True).status() == "pass"
    assert EdaCheckResult("x", False).status() == "fail"
    assert EdaCheckResult("x", None).status() == "unverified"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_eda_adapter.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'hwagent.eda'`

- [ ] **Step 3: Implement the adapter**

```python
# hwagent/eda/__init__.py
"""嘉立创EDA execution adapter (external CLI process; no EDA runtime dependency)."""
from .base import EdaAdapter, EdaCheckResult, EdaError, mm_to_mil
from .lceda import LcedaAdapter
```

```python
# hwagent/eda/base.py
"""Adapter contract shared by tests and the lceda implementation."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from ..errors import HwagentError

MIL_PER_MM = 39.37007874015748


def mm_to_mil(mm: float) -> float:
    return float(mm) * MIL_PER_MM


def mil_to_mm(mil: float) -> float:
    return float(mil) / MIL_PER_MM


class EdaError(HwagentError):
    """Editor CLI failure -> exit code 1."""


@dataclass
class EdaCheckResult:
    name: str
    passed: bool | None
    details: list[dict] = field(default_factory=list)

    def status(self) -> str:
        if self.passed is None:
            return "unverified"
        return "pass" if self.passed else "fail"


class EdaAdapter(Protocol):
    available: bool

    def open(self, eprj3: str | Path) -> str: ...
    def open_bare(self) -> str: ...
    def close(self, session: str) -> None: ...
    def invoke(self, session: str, js: str, timeout_ms: int = 120000) -> Any: ...
    def format_validate(self, path: str | Path) -> dict: ...
```

```python
# hwagent/eda/lceda.py
"""Drive the installed lceda-pro CLI.

Every call strips ELECTRON_RUN_AS_NODE (VSCode exports it) and parses the
JSON envelope the CLI prints. Business success is decided by the returned
envelope, not by the process exit code alone.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from .base import EdaAdapter, EdaError


def _clean_env() -> dict:
    env = os.environ.copy()
    env.pop("ELECTRON_RUN_AS_NODE", None)
    return env


def _parse_envelope(stdout: str) -> dict:
    for line in reversed([ln for ln in stdout.splitlines() if ln.strip()]):
        try:
            doc = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(doc, dict) and "ok" in doc:
            return doc
    raise EdaError(f"CLI 输出不是 JSON 信封: {stdout[:200]}")


class LcedaAdapter:
    def __init__(self, binary: str = "lceda-pro", timeout: int = 120_000,
                 runner=None):
        self.binary = binary
        self.timeout = timeout
        self._runner = runner or self._default_runner

    @property
    def available(self) -> bool:
        return shutil.which(self.binary) is not None

    def _default_runner(self, args, timeout, env):
        try:
            p = subprocess.run(args, capture_output=True, text=True,
                               timeout=timeout, env=env)
        except FileNotFoundError as e:
            raise EdaError(f"找不到 {self.binary}") from e
        except subprocess.TimeoutExpired as e:
            raise EdaError(f"CLI 超时: {' '.join(args[:3])}") from e
        return p.returncode, p.stdout, p.stderr

    def _run(self, args, timeout=None):
        rc, out, err = self._runner(args, timeout or self.timeout, _clean_env())
        try:
            env = _parse_envelope(out)
        except EdaError:
            if rc != 0:
                raise EdaError(f"CLI 失败 ({rc}): {err[:200]}")
            raise
        if rc != 0 or not env.get("ok"):
            e = env.get("error") or {}
            raise EdaError(f"{e.get('code', 'CLI_ERROR')}: {e.get('message', err[:200])}")
        return env.get("value")

    def open(self, eprj3: str | Path) -> str:
        v = self._run([self.binary, "open", "--path", str(eprj3),
                       "--headless", "true"])
        return v["sessionId"]

    def open_bare(self) -> str:
        v = self._run([self.binary, "open", "--headless", "true"])
        return v["sessionId"]

    def close(self, session: str) -> None:
        try:
            self._run([self.binary, "session", "close", session])
        except EdaError:
            pass

    def invoke(self, session: str, js: str, timeout_ms: int = 120_000):
        fd, path = tempfile.mkstemp(prefix="hwagent-eda-", suffix=".js")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(js)
            return self._run(
                [self.binary, "invoke", "--session", session,
                 "--code-file", path, "--timeout", str(timeout_ms)],
                timeout=max(30, timeout_ms / 1000 + 15))
        finally:
            try:
                os.unlink(path)
            except FileNotFoundError:
                pass

    def format_validate(self, path: str | Path) -> dict:
        return self._run([self.binary, "format", "validate",
                          "--file", str(path)])
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_eda_adapter.py -v`
Expected: 7 passed

- [ ] **Step 5: Commit**

```bash
git add hwagent/eda tests/test_eda_adapter.py
git commit -m "feat(eda): subprocess adapter with session/envelope handling"
```

---

### Task 2: Project scaffold — create, copy, reuse docs, cleanup

**Files:**
- Create: `hwagent/eda/project.py`
- Test: `tests/test_eda_project.py`

**Interfaces:**
- Consumes: `LcedaAdapter`, `EdaError`, `hwagent.fsutil.atomic_write_text`
- Produces: `EdaProject(folder, file, uuid, session, schematic, pcb)`; `scaffold(adapter, project_root, name) -> EdaProject`; `EdaProject.close(adapter)`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_eda_project.py
import json
import shutil
from pathlib import Path

import pytest

from hwagent.eda.project import EdaProject, scaffold


class FakeAdapter:
    def __init__(self, projects_root: Path, slug: str):
        self.projects_root = projects_root
        self.slug = slug
        self.available = True
        self.sessions = []

    def open_bare(self):
        self.sessions.append("bare")
        return "bare"

    def open(self, path):
        self.sessions.append(str(path))
        return "copy"

    def close(self, session):
        pass

    def invoke(self, session, js, timeout_ms=120000):
        if "createProject" in js:
            folder = self.projects_root / self.slug
            (folder / "sch" / "Schematic1").mkdir(parents=True)
            (folder / "pcb").mkdir()
            (folder / f"{self.slug}.eprj3").write_text("{}")
            return {"uuid": "p1", "name": self.slug,
                    "paths": [str(self.projects_root)],
                    "schs": [{"name": "Schematic1", "uuid": "s1",
                              "page": [{"name": "P1", "uuid": "pg1"}]}],
                    "pcbs": [{"name": "PCB1", "uuid": "pcb1"}]}
        if "deleteProject" in js:
            shutil.rmtree(self.projects_root / self.slug, ignore_errors=True)
            return True
        return {"schs": [{"name": "Schematic1", "uuid": "s1",
                          "page": [{"name": "P1", "uuid": "pg1"}]}],
                "pcbs": [{"name": "PCB1", "uuid": "pcb1"}]}


def test_scaffold_copies_and_reuses_docs(tmp_path):
    root = tmp_path / "projroot"
    root.mkdir()
    adapter = FakeAdapter(root, "hwagent-test-abcd1234")
    eda = scaffold(adapter, tmp_path / "workspace", "test")
    assert eda.folder == tmp_path / "workspace" / "project.eprj3"
    assert eda.file.exists()
    assert eda.schematic["name"] == "Schematic1"
    assert eda.pcb["name"] == "PCB1"
    assert not (root / "hwagent-test-abcd1234").exists()  # original cleaned
    eda.close(adapter)


def test_scaffold_refuses_existing_target(tmp_path):
    root = tmp_path / "projroot"
    root.mkdir()
    (tmp_path / "workspace" / "project.eprj3").mkdir(parents=True)
    adapter = FakeAdapter(root, "hwagent-test-abcd1234")
    with pytest.raises(Exception):
        scaffold(adapter, tmp_path / "workspace", "test")


@pytest.mark.skipif(shutil.which("lceda-pro") is None,
                    reason="嘉立创EDA CLI 未安装")
def test_scaffold_live(tmp_path):
    from hwagent.eda.lceda import LcedaAdapter
    eda = scaffold(LcedaAdapter(), tmp_path, "hwagent-live")
    assert eda.file.exists()
    assert eda.schematic["page"]["name"] == "P1"
    eda.close(LcedaAdapter())
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_eda_project.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'hwagent.eda.project'`

- [ ] **Step 3: Implement scaffolding**

```python
# hwagent/eda/project.py
"""Create a fresh .eprj3 in the editor workspace, copy it into the project,
and reopen the copy. The editor workspace original is deleted when possible."""
from __future__ import annotations

import json
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path

from .base import EdaError

SCAFFOLD_JS = r"""
const name = __NAME__;
const uuid = await eda.dmt_Project.createProject(
  name, name, undefined, undefined, 'hwagent generated');
if (!uuid) throw new Error('createProject returned undefined');
const opened = await eda.dmt_Project.openProject(uuid);
if (!opened) throw new Error('openProject failed');
const ready = await eda.dmt_Project.waitForReady(uuid, 60000);
let schs = await eda.dmt_Schematic.getAllSchematicsInfo();
if (!schs || !schs.length) {
  await eda.dmt_Schematic.createSchematic();
  await new Promise(r => eda.sys_Timer.setTimeoutTimer('s1', 2500, r));
}
let pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
if (!pcbs || !pcbs.length) {
  await eda.dmt_Pcb.createPcb();
  await new Promise(r => eda.sys_Timer.setTimeoutTimer('s2', 2500, r));
}
await eda.dmt_Project.waitForReady(uuid, 60000);
schs = await eda.dmt_Schematic.getAllSchematicsInfo();
pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
const paths = await eda.sys_FileSystem.getProjectsPaths();
return { uuid, name, ready, paths, schs, pcbs };
"""

CLEANUP_JS = r"""
const uuid = __UUID__;
const deleted = await eda.dmt_Project.deleteProject(uuid);
return { deleted };
"""

COPY_DOCS_JS = r"""
const uuid = __UUID__;
await eda.dmt_Project.waitForReady(uuid, 60000).catch(() => false);
const schs = await eda.dmt_Schematic.getAllSchematicsInfo();
const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
return { schs, pcbs };
"""


@dataclass
class EdaProject:
    folder: Path
    file: Path
    uuid: str
    session: str
    schematic: dict
    pcb: dict

    def close(self, adapter) -> None:
        adapter.close(self.session)


def _slug(name: str) -> str:
    safe = "".join(c if c.isalnum() or c == "-" else "-" for c in name.lower())
    safe = "-".join(x for x in safe.split("-") if x)[:40] or "board"
    return f"hwagent-{safe}-{uuid.uuid4().hex[:8]}"


def _locate(paths: list[str], slug: str) -> Path:
    for raw in paths:
        candidate = Path(raw) / slug
        if (candidate / f"{slug}.eprj3").exists():
            return candidate
    raise EdaError(f"找不到新建工程目录 {slug} in {paths}")


def _docs(payload: dict) -> tuple[dict, dict]:
    schs, pcbs = payload.get("schs") or [], payload.get("pcbs") or []
    if not schs or not pcbs:
        raise EdaError("工程缺少原理图或 PCB 文档")
    s = schs[0]
    page = (s.get("page") or [{}])[0]
    return ({"name": s["name"], "uuid": s["uuid"],
             "page": {"name": page.get("name", "P1"), "uuid": page.get("uuid")}},
            {"name": pcbs[0]["name"], "uuid": pcbs[0]["uuid"]})


def scaffold(adapter, project_root: str | Path, name: str) -> EdaProject:
    root = Path(project_root)
    target = root / "project.eprj3"
    if target.exists():
        raise EdaError(f"{target} 已存在")
    slug = _slug(name)
    bare = adapter.open_bare()
    try:
        payload = adapter.invoke(bare, SCAFFOLD_JS.replace("__NAME__", json.dumps(slug)))
        src = _locate(payload.get("paths") or [], slug)
        tmp = root / f".project.eprj3.{uuid.uuid4().hex[:6]}"
        shutil.copytree(src, tmp)
        tmp.replace(target)
        try:
            adapter.invoke(bare, CLEANUP_JS.replace("__UUID__", json.dumps(payload["uuid"])))
        except Exception:  # noqa: BLE001 - cleanup is best effort
            pass
    finally:
        adapter.close(bare)

    file = next(target.glob("*.eprj3"), None)
    if file is None:
        raise EdaError(f"{target} 中没有 .eprj3 文件")
    session = adapter.open(file)
    try:
        docs = adapter.invoke(session, COPY_DOCS_JS.replace(
            "__UUID__", json.dumps(payload["uuid"])))
    except Exception:
        adapter.close(session)
        raise
    schematic, pcb = _docs(docs)
    return EdaProject(folder=target, file=file, uuid=payload["uuid"],
                      session=session, schematic=schematic, pcb=pcb)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_eda_project.py -v`
Expected: 2 passed, 1 skipped (unless the CLI is installed, then 3 passed)

- [ ] **Step 5: Commit**

```bash
git add hwagent/eda/project.py tests/test_eda_project.py
git commit -m "feat(eda): scaffold/copy/reopen .eprj3 projects"
```

---

### Task 3: Runtime part resolution + schematic layout/writer

**Files:**
- Create: `hwagent/eda/parts.py`
- Create: `hwagent/schgen/__init__.py`
- Create: `hwagent/schgen/layout.py`
- Create: `hwagent/schgen/emit.py`
- Create: `hwagent/schgen/writer.py`
- Test: `tests/test_schgen.py`

**Interfaces:**
- Consumes: `EdaProject`, `LcedaAdapter`, `board_doc`, `Catalog`
- Produces: `RuntimePart`; `resolve_parts(adapter, session, lcscs) -> dict[str, RuntimePart]`; `layout_schematic(board_doc, runtime_parts) -> dict`; `emit_js(job) -> str`; `write_schematic(adapter, eda, board_doc, runtime_parts) -> dict` returning `{placed, stubs, labels, flags, erc, erc_rules, errors, map}`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_schgen.py
import json
import shutil
from pathlib import Path

import pytest

from hwagent.circuits import build as build_circuit
from hwagent.planner.rules_fallback import plan
from hwagent.schgen.layout import layout_schematic
from hwagent.schgen.emit import emit_js


class FakeParts:
    def __init__(self):
        self.parts = {
            "C7707": {"lcsc": "C7707", "mpn": "TLC555QDRG4",
                      "library_uuid": "LIB", "symbol_name": "TLC555QDRG4",
                      "symbol_uuid": "S1", "footprint_name": "SOIC-8",
                      "footprint_uuid": "F1", "device_uuid": "D1"},
        }

    def __getitem__(self, k):
        return self.parts[k]


def test_layout_is_deterministic():
    spec = plan("555 呼吸灯")
    design = build_circuit("ne555_blinker_v1", spec)
    board = {"instances": design.instances, "nets": design.nets}
    runtime = FakeParts()
    a = layout_schematic(board, runtime)
    b = layout_schematic(board, runtime)
    assert a == b
    assert len(a["parts"]) == len(design.instances)
    assert {p["designator"] for p in a["parts"]} == set(design.instances)
    assert a["nets"] == design.nets


def test_emit_contains_parts_and_nets():
    spec = plan("555 呼吸灯")
    design = build_circuit("ne555_blinker_v1", spec)
    runtime = FakeParts()
    # layout only reads parts used by this board; fake the rest with a generic record
    class AnyParts:
        def __getitem__(self, k):
            return {"lcsc": k, "mpn": "X", "library_uuid": "LIB",
                    "symbol_name": "X", "symbol_uuid": "S", "footprint_name": "0805",
                    "footprint_uuid": "F", "device_uuid": "D"}
    job = layout_schematic({"instances": design.instances, "nets": design.nets},
                           AnyParts())
    js = emit_js(job)
    assert "sch_SourcePrimitiveComponent.add" in js
    assert "sch_SourcePrimitiveWire.add" in js
    assert "GND" in js and "CAP" in js
    assert '"designator": "U1"' in js or "'designator': 'U1'" in js


@pytest.mark.skipif(shutil.which("lceda-pro") is None,
                    reason="嘉立创EDA CLI 未安装")
def test_write_schematic_live(tmp_path):
    from hwagent.config import Config
    from hwagent.eda.lceda import LcedaAdapter
    from hwagent.eda.parts import resolve_parts
    from hwagent.eda.project import scaffold
    from hwagent.parts.catalog import Catalog

    class Cfg(Config):
        pass

    adapter = LcedaAdapter()
    eda = scaffold(adapter, tmp_path, "hwagent-sch-live")
    try:
        spec = plan("555 呼吸灯")
        design = build_circuit("ne555_blinker_v1", spec)
        board = {"instances": design.instances, "nets": design.nets}
        runtime = resolve_parts(adapter, eda.session,
                                [i["lcsc"] for i in design.instances.values()])
        out = __import__("hwagent.schgen.writer", fromlist=["write_schematic"]).write_schematic(
            adapter, eda, board, runtime)
        assert out["erc"] is True
        assert out["stubs"] > 0
    finally:
        eda.close(adapter)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_schgen.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'hwagent.schgen'`

- [ ] **Step 3: Implement part resolution, layout, emitter, writer**

```python
# hwagent/eda/parts.py
"""Resolve LCSC ids to live library symbols/footprints in the open session."""
from __future__ import annotations

import json
from dataclasses import dataclass

from .base import EdaError

RESOLVE_JS = r"""
const ids = __IDS__;
const out = {};
for (const c of ids) {
  const d = await eda.lib_Device.getByLcscIds(c);
  if (!d) { out[c] = null; continue; }
  const p = d.otherProperty || {};
  out[c] = {
    lcsc: c,
    mpn: p['Manufacturer Part'] || d.name || '',
    library_uuid: d.libraryUuid,
    symbol_name: d.symbolName || (d.symbol && d.symbol.name) || d.name || '',
    symbol_uuid: d.symbolUuid || (d.symbol && d.symbol.uuid),
    footprint_name: d.footprintName || (d.footprint && d.footprint.name) || '',
    footprint_uuid: d.footprintUuid || (d.footprint && d.footprint.uuid),
    device_uuid: d.uuid,
  };
}
return out;
"""


@dataclass(frozen=True)
class RuntimePart:
    lcsc: str
    mpn: str
    library_uuid: str
    symbol_name: str
    symbol_uuid: str
    footprint_name: str
    footprint_uuid: str
    device_uuid: str


def resolve_parts(adapter, session: str, lcscs: list[str]) -> dict[str, RuntimePart]:
    ids = sorted(set(lcscs))
    raw = adapter.invoke(session, RESOLVE_JS.replace("__IDS__", json.dumps(ids)),
                         timeout_ms=120_000)
    out: dict[str, RuntimePart] = {}
    for lcsc in ids:
        d = raw.get(lcsc)
        if not d or not d.get("library_uuid") or not d.get("symbol_name"):
            raise EdaError(f"{lcsc}: 在线库未找到可放置的符号")
        out[lcsc] = RuntimePart(**d)
    return out
```

```python
# hwagent/schgen/__init__.py
"""Deterministic schematic generation."""
```

```python
# hwagent/schgen/layout.py
"""Place symbols on a deterministic grid; connectivity is drawn as stubs + labels."""
from __future__ import annotations

KIND_ORDER = {"connector": 0, "ic": 1, "mosfet": 2, "switch": 3,
              "resistor": 4, "cap": 5, "led": 6, "testpoint": 7}


def layout_schematic(board_doc: dict, runtime_parts) -> dict:
    instances = board_doc.get("instances") or {}
    refs = sorted(instances, key=lambda r: (KIND_ORDER.get(
        instances[r].get("kind"), 9), r))
    cols = 4
    dx, dy = 460, 380
    parts = []
    for i, ref in enumerate(refs):
        inst = instances[ref]
        rp = runtime_parts[inst["lcsc"]]
        lib = getattr(rp, "library_uuid", None) or rp["library_uuid"]
        sym = getattr(rp, "symbol_name", None) or rp["symbol_name"]
        parts.append({
            "ref": ref,
            "libraryUuid": lib,
            "symbolName": sym,
            "x": (i % cols) * dx,
            "y": -(i // cols) * dy,
            "rotation": 0,
            "designator": ref,
        })
    return {"parts": parts, "nets": board_doc.get("nets") or {}}
```

```python
# hwagent/schgen/emit.py
"""JS payload for the schematic Source API (stubs + net labels/flags)."""
from __future__ import annotations

import json

TEMPLATE = r"""
const JOB = __JOB__;
const projectId = (await eda.dmt_Project.getCurrentProjectInfo()).uuid;
const schs = await eda.dmt_Schematic.getAllSchematicsInfo();
const sch = schs[0];
const page = sch.page[0];
const identity = { projectId, schematicName: sch.name, pageName: page.name };
const res = { placed: [], stubs: 0, labels: 0, flags: 0, errors: [], map: [] };
const primIds = {};
for (const p of JOB.parts) {
  const r = await eda.sch_SourcePrimitiveComponent.add({
    ...identity, libraryUuid: p.libraryUuid, name: p.symbolName,
    x: p.x, y: p.y, designator: p.designator, rotation: p.rotation
  });
  res.placed.push({ ref: p.ref, ok: r.ok, code: r.ok ? undefined : r.error.code });
  if (r.ok) primIds[p.ref] = r.value.primitiveId;
  else res.errors.push('add ' + p.ref + ': ' + r.error.code);
}
await eda.sch_SourceDocument.waitForPersistReady({ projectId }).catch(() => {});
const pinByDes = {};
for (const p of JOB.parts) {
  if (!primIds[p.ref]) continue;
  const g = await eda.sch_SourcePin.getGeometry({ ...identity, primitiveId: primIds[p.ref] });
  if (g.ok) pinByDes[p.ref] = g.value;
  else res.errors.push('pinGeo ' + p.ref + ': ' + g.error.code);
}
const sideSeq = {};
const done = new Set();
const dirOf = { left: [-1, 0], right: [1, 0], top: [0, 1], bottom: [0, -1] };
for (const net of Object.keys(JOB.nets)) {
  for (const member of JOB.nets[net]) {
    const dot = member.indexOf('.');
    const ref = member.slice(0, dot), pin = member.slice(dot + 1);
    const list = pinByDes[ref] || [];
    const g = list.find(x => String(x.pinNumber) === String(pin));
    if (!g) { res.errors.push('noPin ' + member); continue; }
    const key = ref + '@' + Math.round(g.x) + ',' + Math.round(g.y);
    if (done.has(key)) continue;
    done.add(key);
    const [dx, dy] = dirOf[g.side] || [1, 0];
    const sk = ref + ':' + g.side;
    let len = 20;
    if (['left', 'right', 'top', 'bottom'].includes(g.side)) {
      sideSeq[sk] = (sideSeq[sk] || 0) + 1;
      len = 20 + 12 * ((sideSeq[sk] - 1) % 4);
    }
    const ex = g.x + dx * len, ey = g.y + dy * len;
    const w = await eda.sch_SourcePrimitiveWire.add({ ...identity,
      line: [[g.x, g.y], [ex, ey]], net });
    if (!w.ok) { res.errors.push('wire ' + member + ': ' + w.error.code); continue; }
    res.stubs++;
    const entry = { ref, pin, net, componentId: primIds[ref],
                    wireId: (w.value || {}).primitiveId };
    if (net === 'GND' && dy === -1) {
      const f = await eda.sch_SourcePrimitiveComponent.addNetFlag({
        ...identity, type: 'Ground', net, x: ex, y: ey });
      if (f.ok) { res.flags++; entry.flagId = (f.value || {}).primitiveId; }
      else res.errors.push('flag ' + member + ': ' + f.error.code);
    } else if (net === '+5V' && dy === 1) {
      const f = await eda.sch_SourcePrimitiveComponent.addNetFlag({
        ...identity, type: 'Power', net, x: ex, y: ey });
      if (f.ok) { res.flags++; entry.flagId = (f.value || {}).primitiveId; }
      else res.errors.push('flag ' + member + ': ' + f.error.code);
    } else {
      const l = await eda.sch_SourcePrimitiveAttribute.addNetLabel({
        ...identity, net, x: ex, y: ey });
      if (l.ok) { res.labels++; entry.labelId = (l.value || {}).primitiveId; }
      else res.errors.push('label ' + member + ': ' + l.error.code);
    }
    res.map.push(entry);
  }
}
await eda.sch_SourceDocument.waitForPersistReady({ projectId }).catch(() => {});
await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 60000 }).catch(() => {});
res.erc = await eda.sch_Drc.check(true, false, false);
const details = await eda.sch_Drc.check(true, false, true);
res.erc_rules = Array.isArray(details) ? [...new Set(details.map(v => v.rule))] : [];
res.erc_detail = Array.isArray(details) ? details.length : 0;
return res;
"""


def emit_js(job: dict) -> str:
    return TEMPLATE.replace("__JOB__", json.dumps(job, ensure_ascii=False))
```

```python
# hwagent/schgen/writer.py
"""Write the schematic, persist the pin/primitive map, and gate on ERC."""
from __future__ import annotations

import json
from pathlib import Path

from ..eda.base import EdaError
from ..fsutil import atomic_write_text
from .emit import emit_js
from .layout import layout_schematic


def _schematic_file(eda) -> Path | None:
    page = eda.schematic["page"]["name"]
    for p in (eda.folder / "sch").rglob(f"{page}.esch2"):
        return p
    return None


def write_schematic(adapter, eda, board_doc: dict, runtime_parts) -> dict:
    job = layout_schematic(board_doc, runtime_parts)
    out = adapter.invoke(eda.session, emit_js(job), timeout_ms=240_000)
    atomic_write_text(eda.folder.parent / "design_map.json",
                      json.dumps(out.get("map") or [], ensure_ascii=False, indent=2))
    path = _schematic_file(eda)
    if path is not None:
        v = adapter.format_validate(path)
        if v.get("ok") is False:
            raise EdaError(f"原理图格式校验失败: {json.dumps(v, ensure_ascii=False)[:300]}")
    if not out.get("erc"):
        raise EdaError("原理图 ERC 未通过: " + ", ".join(out.get("erc_rules") or []))
    return out
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_schgen.py -v`
Expected: 2 passed, 1 skipped (or 3 passed live)

- [ ] **Step 5: Commit**

```bash
git add hwagent/eda/parts.py hwagent/schgen tests/test_schgen.py
git commit -m "feat(schgen): live part resolution + Source-API schematic writer"
```

---

### Task 4: PCB placer (mm→mil, edge anchoring, no overlap)

**Files:**
- Create: `hwagent/pcbgen/__init__.py`
- Create: `hwagent/pcbgen/sizes.py`
- Create: `hwagent/pcbgen/placer.py`
- Test: `tests/test_pcb_placer.py`

**Interfaces:**
- Consumes: `board_doc`, `Catalog`, `mm_to_mil`
- Produces: `Placement(ref, x, y, rotation, layer)`; `package_size_mil(package) -> (w,h)`; `place(board_doc, catalog) -> dict[str, Placement]`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_pcb_placer.py
from pathlib import Path

from hwagent.circuits import build as build_circuit
from hwagent.netlist import build as build_netlist
from hwagent.parts.catalog import Catalog
from hwagent.parts.selector import select
from hwagent.pcbgen.placer import place
from hwagent.planner.rules_fallback import plan

ROOT = Path(__file__).resolve().parents[1]
CAT = Catalog.load(ROOT / "hardware-knowledge/parts/catalog.json")


def _board(prompt):
    spec = plan(prompt)
    design = build_circuit(spec["design"]["circuit"], spec)
    sel = select(design.parts, CAT)
    built = build_netlist(spec, design, sel, CAT)
    return built.board_doc


def _assert_ok(board, placements):
    o = board["board"]["outline"]
    assert len(placements) == len(board["instances"])
    # all inside the board (component center inside the outline inset)
    for ref, p in placements.items():
        assert -o["width_mm"] * 39.3700787 / 2 < p.x < o["width_mm"] * 39.3700787 / 2
        assert -o["height_mm"] * 39.3700787 / 2 < p.y < o["height_mm"] * 39.3700787 / 2


def test_555_placement_inside_board():
    board = _board("555 呼吸灯")
    placements = place(board, CAT)
    _assert_ok(board, placements)
    assert placements["J1"].x < 0  # USB-C on the left edge


def test_ch340n_placement_inside_board():
    board = _board("CH340N 转串口")
    placements = place(board, CAT)
    _assert_ok(board, placements)
    assert placements["J1"].x < 0 and placements["J2"].x > 0


def test_placements_do_not_overlap():
    board = _board("555 呼吸灯")
    placements = place(board, CAT)

    def rect(ref):
        inst = board["instances"][ref]
        from hwagent.pcbgen.sizes import package_size_mil
        w, h = package_size_mil(inst["package"])
        p = placements[ref]
        return (p.x - w / 2, p.y - h / 2, p.x + w / 2, p.y + h / 2)

    boxes = {r: rect(r) for r in placements}
    refs = sorted(boxes)
    for i, a in enumerate(refs):
        for b in refs[i + 1:]:
            ax0, ay0, ax1, ay1 = boxes[a]
            bx0, by0, bx1, by1 = boxes[b]
            assert ax1 <= bx0 or bx1 <= ax0 or ay1 <= by0 or by1 <= ay0, (a, b)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_pcb_placer.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'hwagent.pcbgen'`

- [ ] **Step 3: Implement sizes and placement**

```python
# hwagent/pcbgen/__init__.py
"""Deterministic PCB placement/routing."""
```

```python
# hwagent/pcbgen/sizes.py
"""Package -> approximate courtyard size in mil. Conservative, deterministic."""
from __future__ import annotations

_SIZES = {
    "0805": (80, 50),
    "SOT-23-3": (110, 60),
    "SOT-23-6": (110, 70),
    "SOIC-8": (200, 160),
    "SOP-8": (200, 160),
    "ESOP-8": (200, 200),
    "USB-C-SMD": (350, 300),
    "HDR-TH-4P": (220, 140),
    "SW-SMD-4P": (200, 200),
    "LED-SMD-4P": (90, 90),
}


def package_size_mil(package: str) -> tuple[float, float]:
    pkg = str(package or "")
    for key in sorted(_SIZES, key=len, reverse=True):
        if pkg.upper().startswith(key.upper()):
            return _SIZES[key]
    if "SOIC-8" in pkg or "SOP-8" in pkg:
        return _SIZES["SOIC-8"]
    if pkg.startswith("HDR"):
        return _SIZES["HDR-TH-4P"]
    if pkg.startswith("LED"):
        return _SIZES["LED-SMD-4P"]
    return (120, 120)
```

```python
# hwagent/pcbgen/placer.py
"""Deterministic placement: connectors on edges, then shelf/scan packing."""
from __future__ import annotations

from dataclasses import dataclass

from ..eda.base import mm_to_mil
from ..errors import DesignError
from .sizes import package_size_mil


@dataclass(frozen=True)
class Placement:
    ref: str
    x: float
    y: float
    rotation: float = 0.0
    layer: int = 1


def _overlap(a, b) -> bool:
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def _box(p: Placement, w: float, h: float):
    return (p.x - w / 2, p.y - h / 2, p.x + w / 2, p.y + h / 2)


def place(board_doc: dict, catalog=None) -> dict[str, Placement]:
    outline = board_doc["board"]["outline"]
    if outline.get("shape") == "circle":
        raise DesignError("placer 暂只支持矩形板框")
    w = mm_to_mil(outline["width_mm"])
    h = mm_to_mil(outline["height_mm"])
    x0, y0, x1, y1 = -w / 2, -h / 2, w / 2, h / 2
    margin = 60.0
    inner = (x0 + margin, y0 + margin, x1 - margin, y1 - margin)
    instances = board_doc["instances"]
    sizes = {r: package_size_mil(i.get("package")) for r, i in instances.items()}
    placements: dict[str, Placement] = {}
    occupied = []

    # Connectors/switch anchor to edges first.
    connectors = [r for r, i in instances.items() if i.get("kind") == "connector"]
    switch = [r for r, i in instances.items() if i.get("kind") == "switch"]
    left = [r for r in connectors
            if "USB" in str(instances[r].get("package", "")).upper()]
    right = [r for r in connectors if r not in left]
    for ref in left[:1]:
        cw, ch = sizes[ref]
        p = Placement(ref, x0 + cw / 2 + 20, 0, 0)
        placements[ref] = p
        occupied.append(_box(p, cw, ch))
    for ref in right[:1]:
        cw, ch = sizes[ref]
        p = Placement(ref, x1 - cw / 2 - 20, 0, 0)
        placements[ref] = p
        occupied.append(_box(p, cw, ch))
    if switch:
        ref = sorted(switch)[0]
        cw, ch = sizes[ref]
        p = Placement(ref, x1 - cw / 2 - 20, y0 + ch / 2 + 40, 0)
        placements[ref] = p
        occupied.append(_box(p, cw, ch))

    rest = [r for r in instances if r not in placements]
    rest.sort(key=lambda r: (-sizes[r][1], r))
    step = 20.0
    for ref in rest:
        cw, ch = sizes[ref]
        found = None
        y = inner[3] - ch / 2
        while y >= inner[1] + ch / 2 and found is None:
            x = inner[0] + cw / 2
            while x <= inner[2] - cw / 2:
                candidate = Placement(ref, x, y, 0)
                box = _box(candidate, cw, ch)
                if (box[0] >= inner[0] and box[2] <= inner[2]
                        and box[1] >= inner[1] and box[3] <= inner[3]
                        and not any(_overlap(box, o) for o in occupied)):
                    found = candidate
                    break
                x += step
            y -= step
        if found is None:
            raise DesignError(f"{ref}: 板框内放不下 {cw}x{ch} mil 封装")
        placements[ref] = found
        occupied.append(_box(found, cw, ch))
    return placements
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_pcb_placer.py -v`
Expected: 3 passed

- [ ] **Step 5: Commit**

```bash
git add hwagent/pcbgen tests/test_pcb_placer.py
git commit -m "feat(pcbgen): deterministic edge-anchored placement"
```

---

### Task 5: PCB writer — outline, components, pad-net assignment, geometry

**Files:**
- Create: `hwagent/pcbgen/emit.py`
- Create: `hwagent/pcbgen/writer.py`
- Test: `tests/test_pcb_writer.py`

**Interfaces:**
- Consumes: `EdaProject`, `LcedaAdapter`, `Placement`, `RuntimePart`, `board_doc`
- Produces: `emit_place_js(job) -> str`; `write_pcb(adapter, eda, board_doc, placements, runtime_parts) -> dict` returning `{components, pads, nets, errors}` where each pad is `{ref,pin,x,y,w,h,net,layer}`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_pcb_writer.py
import shutil
from pathlib import Path

import pytest

from hwagent.circuits import build as build_circuit
from hwagent.eda.base import mm_to_mil
from hwagent.netlist import build as build_netlist
from hwagent.parts.catalog import Catalog
from hwagent.parts.selector import select
from hwagent.pcbgen.emit import emit_place_js
from hwagent.pcbgen.placer import place
from hwagent.planner.rules_fallback import plan

ROOT = Path(__file__).resolve().parents[1]
CAT = Catalog.load(ROOT / "hardware-knowledge/parts/catalog.json")


def _job():
    spec = plan("555 呼吸灯")
    design = build_circuit("ne555_blinker_v1", spec)
    sel = select(design.parts, CAT)
    built = build_netlist(spec, design, sel, CAT)
    board = built.board_doc
    placements = place(board, CAT)
    runtime = {inst["lcsc"]: {"library_uuid": "LIB", "device_uuid": "DEV-"+ref}
               for ref, inst in board["instances"].items()}
    return board, placements, runtime


def test_emit_place_js_contains_outline_and_pads():
    board, placements, runtime = _job()
    js = emit_place_js(board, placements, runtime)
    assert "pcb_PrimitivePolyline.create" in js
    assert "pcb_PrimitiveComponent.create" in js
    assert "pcb_PrimitivePad.modify" in js
    assert "GND" in js and "CAP" in js


@pytest.mark.skipif(shutil.which("lceda-pro") is None,
                    reason="嘉立创EDA CLI 未安装")
def test_write_pcb_live(tmp_path):
    from hwagent.eda.lceda import LcedaAdapter
    from hwagent.eda.parts import resolve_parts
    from hwagent.eda.project import scaffold
    from hwagent.pcbgen.writer import write_pcb

    spec = plan("555 呼吸灯")
    design = build_circuit("ne555_blinker_v1", spec)
    sel = select(design.parts, CAT)
    built = build_netlist(spec, design, sel, CAT)
    adapter = LcedaAdapter()
    eda = scaffold(adapter, tmp_path, "hwagent-pcb-live")
    try:
        runtime = resolve_parts(adapter, eda.session,
                                [i["lcsc"] for i in built.board_doc["instances"].values()])
        placements = place(built.board_doc, CAT)
        out = write_pcb(adapter, eda, built.board_doc, placements, runtime)
        assert out["components"] == len(built.board_doc["instances"])
        assert out["pads"]
        assert not out["errors"]
    finally:
        eda.close(adapter)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_pcb_writer.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'hwagent.pcbgen.emit'`

- [ ] **Step 3: Implement the PCB emitter and writer**

```python
# hwagent/pcbgen/emit.py
"""Canvas-API payload: outline, components, pad nets; returns pad geometry."""
from __future__ import annotations

import json

from ..eda.base import mm_to_mil

TEMPLATE = r"""
const JOB = __JOB__;
const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
const pcb = pcbs[0];
const tab = await eda.dmt_EditorControl.openDocument(pcb.uuid);
if (tab) { await eda.dmt_EditorControl.waitForDocumentReady(tab, 60000);
           await eda.dmt_EditorControl.activateDocument(tab); }
await new Promise(r => eda.sys_Timer.setTimeoutTimer('p0', 1200, r));
const res = { components: 0, pads: [], errors: [], nets: [] };

// clear existing components and board-outline polylines
const existing = await eda.pcb_PrimitiveComponent.getAllPrimitiveId();
if (existing && existing.length) await eda.pcb_PrimitiveComponent.delete(existing).catch(() => {});
const prims = await eda.pcb_Document.getPrimitivesInRegion(-1000000, 1000000, 1000000, -1000000, false);
const outlineIds = [];
for (const p of (prims || [])) {
  let layer = null, id = null;
  try { layer = p.getState_Layer(); id = p.getState_PrimitiveId(); } catch (e) {}
  if (layer === 11 && id) outlineIds.push(id);
}
if (outlineIds.length) await eda.pcb_PrimitivePolyline.delete(outlineIds).catch(() => {});

const o = JOB.outline;
let poly;
if (o.shape === 'circle') {
  poly = eda.pcb_MathPolygon.createPolygon(['CIRCLE', 0, 0, o.radius_mil]);
} else {
  poly = eda.pcb_MathPolygon.createPolygon(['R', -o.width_mil / 2, -o.height_mil / 2,
                                            o.width_mil, o.height_mil, 0, 0]);
}
await eda.pcb_PrimitivePolyline.create('', 11, poly, 10, false);
for (const p of JOB.parts) {
  try {
    const comp = await eda.pcb_PrimitiveComponent.create(
      { libraryUuid: p.libraryUuid, uuid: p.deviceUuid }, 1, p.x, p.y, p.rotation, false);
    if (!comp) { res.errors.push('create ' + p.ref); continue; }
    if (comp.setState_Designator) comp.setState_Designator(p.ref);
    if (comp.done) await comp.done();
    const cid = comp.getState_PrimitiveId();
    const pins = await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(cid);
    for (const pin of (pins || [])) {
      const num = pin.getState_PadNumber();
      const net = (JOB.pinMap[p.ref] || {})[num] || '';
      if (!net) continue;
      const padId = pin.getState_PrimitiveId();
      await eda.pcb_PrimitivePad.modify(padId, { net });
      const pad = await eda.pcb_PrimitivePad.get(padId);
      let w = 40, h = 40;
      let shape = pad.getState_Pad ? pad.getState_Pad() : null;
      if (Array.isArray(shape)) {
        if (shape[0] === 'RECT') { w = Number(shape[1]) || 40; h = Number(shape[2]) || 40; }
        else if (shape[0] === 'ELLIPSE') { w = Number(shape[1]) || 40; h = Number(shape[2]) || 40; }
      }
      res.pads.push({ ref: p.ref, pin: String(num), x: Number(pad.getState_X()),
                      y: Number(pad.getState_Y()), w, h, net,
                      layer: Number(pad.getState_Layer()) || 1 });
    }
    res.components++;
  } catch (e) { res.errors.push(p.ref + ': ' + String(e).slice(0, 120)); }
}
await eda.pcb_Document.save();
await new Promise(r => eda.sys_Timer.setTimeoutTimer('p1', 2000, r));
res.nets = await eda.pcb_Net.getAllNetsName();
return res;
"""


def emit_place_js(board_doc: dict, placements: dict, runtime_parts: dict) -> str:
    outline = board_doc["board"]["outline"]
    if outline.get("shape") == "circle":
        o = {"shape": "circle",
             "radius_mil": mm_to_mil(outline.get("diameter_mm", 45) / 2)}
    else:
        o = {"shape": "rect",
             "width_mil": mm_to_mil(outline["width_mm"]),
             "height_mil": mm_to_mil(outline["height_mm"])}
    pin_map = {}
    for net, members in (board_doc.get("nets") or {}).items():
        for m in members:
            ref, pin = m.split(".", 1)
            pin_map.setdefault(ref, {})[pin] = net
    parts = []
    for ref, p in placements.items():
        inst = board_doc["instances"][ref]
        rp = runtime_parts[inst["lcsc"]]
        lib = getattr(rp, "library_uuid", None) or rp["library_uuid"]
        dev = getattr(rp, "device_uuid", None) or rp["device_uuid"]
        parts.append({"ref": ref, "x": p.x, "y": p.y, "rotation": p.rotation,
                      "libraryUuid": lib, "deviceUuid": dev})
    job = {"outline": o, "parts": parts, "pinMap": pin_map}
    return TEMPLATE.replace("__JOB__", json.dumps(job, ensure_ascii=False))
```

```python
# hwagent/pcbgen/writer.py
"""Place components and assign pad nets; validate the resulting PCB source."""
from __future__ import annotations

import json
from pathlib import Path

from ..eda.base import EdaError
from .emit import emit_place_js


def _pcb_file(eda) -> Path | None:
    for p in (eda.folder / "pcb").glob("*.epcb2"):
        return p
    return None


def write_pcb(adapter, eda, board_doc: dict, placements: dict,
              runtime_parts: dict) -> dict:
    out = adapter.invoke(eda.session,
                         emit_place_js(board_doc, placements, runtime_parts),
                         timeout_ms=300_000)
    if out.get("errors"):
        raise EdaError("PCB 写入错误: " + "; ".join(out["errors"][:5]))
    if out.get("components", 0) != len(board_doc["instances"]):
        raise EdaError(f"PCB 器件数不符: {out.get('components')} != "
                       f"{len(board_doc['instances'])}")
    path = _pcb_file(eda)
    if path is not None:
        v = adapter.format_validate(path)
        if v.get("ok") is False:
            raise EdaError(f"PCB 格式校验失败: {json.dumps(v, ensure_ascii=False)[:300]}")
    return out
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_pcb_writer.py -v`
Expected: 1 passed, 1 skipped (or 2 passed live)

- [ ] **Step 5: Commit**

```bash
git add hwagent/pcbgen/emit.py hwagent/pcbgen/writer.py tests/test_pcb_writer.py
git commit -m "feat(pcbgen): Canvas-API writer + pad net assignment"
```

---

### Task 6: 2-layer grid A* maze router

**Files:**
- Create: `hwagent/pcbgen/router.py`
- Test: `tests/test_router.py`

**Interfaces:**
- Consumes: `board_doc`, `Placement`, `PadInfo`
- Produces: `PadInfo`, `Track`, `Via`, `RouteResult`; `route(board_doc, pads, netlist, step=10, clearance=6) -> RouteResult`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_router.py
from hwagent.pcbgen.router import PadInfo, route


def _board(w=1200, h=800):
    return {"board": {"outline": {"shape": "rect", "width_mm": w / 39.3700787,
                                  "height_mm": h / 39.3700787}},
            "instances": {}, "nets": {}}


def test_two_pad_net_routes():
    pads = [PadInfo("U1", "1", -200, 0, 40, 40, "N1", 1),
            PadInfo("U2", "1", 200, 0, 40, 40, "N1", 1)]
    res = route(_board(), pads, {"N1": ["U1.1", "U2.1"]})
    assert res.unrouted == []
    assert res.tracks


def test_wall_detours():
    pads = [PadInfo("U1", "1", -300, 0, 40, 40, "N1", 1),
            PadInfo("U2", "1", 300, 0, 40, 40, "N1", 1)]
    # a wall of another net blocks the direct path; a gap exists at y=+200
    wall = [PadInfo("WALL", str(i), x, y, 40, 40, "N2", 1)
            for i, (x, y) in enumerate((x, y) for x in range(-100, 101, 40)
                                       for y in range(-200, 201, 40)
                                       if abs(y) < 200 or x > 100)]
    res = route(_board(), pads + wall, {"N1": ["U1.1", "U2.1"],
                                        "N2": [f"WALL.{i}" for i in range(len(wall))]})
    assert res.unrouted == []
    assert res.tracks


def test_crossing_uses_via():
    pads = [PadInfo("A1", "1", -200, 0, 40, 40, "A", 1),
            PadInfo("A2", "1", 200, 0, 40, 40, "A", 1),
            PadInfo("B1", "1", 0, -200, 40, 40, "B", 1),
            PadInfo("B2", "1", 0, 200, 40, 40, "B", 1)]
    res = route(_board(), pads, {"A": ["A1.1", "A2.1"], "B": ["B1.1", "B2.1"]})
    assert res.unrouted == []
    # at least one net must switch layers to cross
    assert res.vias


def test_555_signal_nets_route():
    from pathlib import Path
    from hwagent.circuits import build as build_circuit
    from hwagent.netlist import build as build_netlist
    from hwagent.parts.catalog import Catalog
    from hwagent.parts.selector import select
    from hwagent.pcbgen.placer import place
    from hwagent.planner.rules_fallback import plan

    root = Path(__file__).resolve().parents[1]
    cat = Catalog.load(root / "hardware-knowledge/parts/catalog.json")
    spec = plan("555 呼吸灯")
    design = build_circuit("ne555_blinker_v1", spec)
    sel = select(design.parts, cat)
    board = build_netlist(spec, design, sel, cat).board_doc
    placements = place(board, cat)
    pads = []
    for ref, inst in board["instances"].items():
        from hwagent.pcbgen.sizes import package_size_mil
        w, h = package_size_mil(inst["package"])
        p = placements[ref]
        # synthetic 2-pin/4-pin pad fan for router-only testing
        for k, pin in enumerate(("1", "2")):
            pads.append(PadInfo(ref, pin, p.x, p.y + (k - 0.5) * h * 0.6,
                                max(30, w * 0.3), max(30, h * 0.3),
                                (board["nets"].get("+5V") and
                                 next((n for n, ms in board["nets"].items()
                                       if f"{ref}.{pin}" in ms), "")), 1))
    res = route(board, pads, board["nets"])
    # GND is poured; all other nets must route
    assert set(res.unrouted) <= {"GND"}
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_router.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'hwagent.pcbgen.router'`

- [ ] **Step 3: Implement the router**

```python
# hwagent/pcbgen/router.py
"""2-layer grid A* maze router.

- 10 mil grid, 6 mil clearance by default.
- GND is skipped (handled by pours); other nets get tracks.
- Each net is routed as a chain: each next pad connects to the existing tree.
- Rip-up/retry with three deterministic net orders; partial results are
  reported honestly via RouteResult.unrouted.
"""
from __future__ import annotations

import heapq
from dataclasses import dataclass, field
from math import ceil

from ..eda.base import mm_to_mil


@dataclass(frozen=True)
class PadInfo:
    ref: str
    pin: str
    x: float
    y: float
    w: float
    h: float
    net: str
    layer: int = 1


@dataclass(frozen=True)
class Track:
    net: str
    layer: int
    x1: float
    y1: float
    x2: float
    y2: float
    width: float


@dataclass(frozen=True)
class Via:
    net: str
    x: float
    y: float
    hole: float = 12
    diameter: float = 24


@dataclass
class RouteResult:
    tracks: list[Track] = field(default_factory=list)
    vias: list[Via] = field(default_factory=list)
    unrouted: list[str] = field(default_factory=list)
    used_editor_fallback: bool = False


class _Grid:
    def __init__(self, x0, y0, x1, y1, step=10):
        self.step = step
        self.x0, self.y0 = x0, y0
        self.nx = int((x1 - x0) // step) + 1
        self.ny = int((y1 - y0) // step) + 1
        self.owner = {1: [[set() for _ in range(self.ny)] for _ in range(self.nx)],
                      2: [[set() for _ in range(self.ny)] for _ in range(self.nx)]}

    def xy(self, ix, iy):
        return self.x0 + ix * self.step, self.y0 + iy * self.step

    def idx(self, x, y):
        return int(round((x - self.x0) / self.step)), int(round((y - self.y0) / self.step))

    def inb(self, ix, iy):
        return 0 <= ix < self.nx and 0 <= iy < self.ny

    def free(self, ix, iy, layer, net):
        if not self.inb(ix, iy):
            return False
        s = self.owner[layer][ix][iy]
        return not s or net in s

    def claim(self, ix, iy, layer, net):
        if self.inb(ix, iy):
            self.owner[layer][ix][iy].add(net)

    def mark_rect(self, x0, y0, x1, y1, net, layers=(1, 2)):
        i0, j0 = self.idx(x0, y0)
        i1, j1 = self.idx(x1, y1)
        for ix in range(min(i0, i1), max(i0, i1) + 1):
            for iy in range(min(j0, j1), max(j0, j1) + 1):
                for layer in layers:
                    self.claim(ix, iy, layer, net)


def _width(net: str) -> float:
    return 32.0 if net in ("+5V", "VBUS", "VCC", "SYS", "BATT") else 10.0


def _astar(grid: _Grid, net: str, start, goals):
    dirs = ((1, 0), (0, 1), (-1, 0), (0, -1))
    sx, sy = start
    st0 = (sx, sy, 1, 4)
    heap = [(0, st0)]
    dist = {st0: 0}
    came = {}
    while heap:
        cost, st = heapq.heappop(heap)
        if cost > dist.get(st, 1e18):
            continue
        x, y, layer, d = st
        if (x, y) in goals:
            path = [(x, y, layer)]
            while st in came:
                st = came[st]
                path.append((st[0], st[1], st[2]))
            return list(reversed(path))
        for nd, (dx, dy) in enumerate(dirs):
            nx, ny = x + dx, y + dy
            if not grid.free(nx, ny, layer, net):
                continue
            step_cost = 1 + (0 if d in (4, nd) else 1)
            ns = (nx, ny, layer, nd)
            nc = cost + step_cost
            if nc < dist.get(ns, 1e18):
                dist[ns] = nc
                came[ns] = st
                heapq.heappush(heap, (nc, ns))
        nl = 3 - layer
        if grid.free(x, y, nl, net):
            ns = (x, y, nl, 4)
            nc = cost + 20
            if nc < dist.get(ns, 1e18):
                dist[ns] = nc
                came[ns] = st
                heapq.heappush(heap, (nc, ns))
    return None


def _path_geometry(grid, path, net, width):
    tracks: list[Track] = []
    vias: list[Via] = []
    if not path:
        return tracks, vias
    run_start = path[0]
    prev = path[0]
    for cur in path[1:]:
        grid.claim(cur[0], cur[1], cur[2], net)
        if cur[2] != prev[2]:
            if prev != run_start:
                tracks.extend(_segments(grid, run_start, prev, net, width))
            x, y = grid.xy(cur[0], cur[1])
            vias.append(Via(net, x, y))
            run_start = cur
        elif (cur[0] - prev[0], cur[1] - prev[1]) != (prev[0] - run_start[0],
                                                       prev[1] - run_start[1]):
            # direction change: emit the completed run
            if prev != run_start:
                tracks.extend(_segments(grid, run_start, prev, net, width))
            run_start = prev
        prev = cur
    if prev != run_start:
        tracks.extend(_segments(grid, run_start, prev, net, width))
    return tracks, vias


def _segments(grid, a, b, net, width):
    x1, y1 = grid.xy(a[0], a[1])
    x2, y2 = grid.xy(b[0], b[1])
    if x1 == x2 and y1 == y2:
        return []
    return [Track(net, a[2], x1, y1, x2, y2, width)]


def _route_one(grid, net, pads):
    width = _width(net)
    tree: set[tuple[int, int]] = set()
    tracks: list[Track] = []
    vias: list[Via] = []
    first = pads[0]
    tree.add(grid.idx(first.x, first.y))
    for pad in pads[1:]:
        goal = grid.idx(pad.x, pad.y)
        # A pad blocked by another net: try its 8 neighbours.
        starts = [goal]
        if not grid.free(goal[0], goal[1], 1, net):
            starts = [(goal[0] + dx, goal[1] + dy) for dx, dy in
                      ((1, 0), (-1, 0), (0, 1), (0, -1))]
        path = None
        for s in starts:
            if not grid.inb(*s):
                continue
            path = _astar(grid, net, s, tree)
            if path:
                break
        if path is None:
            return None
        t, v = _path_geometry(grid, path, net, width)
        tracks.extend(t)
        vias.extend(v)
        tree.update((x, y) for x, y, _ in path)
    return tracks, vias


def route(board_doc: dict, pads: list[PadInfo], netlist: dict,
          step: int = 10, clearance: float = 6.0) -> RouteResult:
    outline = board_doc["board"]["outline"]
    w = mm_to_mil(outline["width_mm"])
    h = mm_to_mil(outline["height_mm"])
    grid = _Grid(-w / 2, -h / 2, w / 2, h / 2, step=step)
    for p in pads:
        if not p.net or p.net == "GND":
            continue
        grid.mark_rect(p.x - p.w / 2 - clearance, p.y - p.h / 2 - clearance,
                       p.x + p.w / 2 + clearance, p.y + p.h / 2 + clearance,
                       p.net)
    by_net: dict[str, list[PadInfo]] = {}
    for p in pads:
        if p.net and p.net != "GND":
            by_net.setdefault(p.net, []).append(p)
    nets = {n: ps for n, ps in by_net.items() if len(ps) >= 2}
    if not nets:
        return RouteResult()

    orders = [
        sorted(nets, key=lambda n: (-_width(n), len(nets[n]), n)),
        sorted(nets, key=lambda n: (len(nets[n]), -_width(n), n)),
        sorted(nets, reverse=True),
    ]
    best: RouteResult | None = None
    for order in orders:
        # reset ownership to obstacles
        for layer in (1, 2):
            for ix in range(grid.nx):
                for iy in range(grid.ny):
                    grid.owner[layer][ix][iy] = set()
        for p in pads:
            if p.net and p.net != "GND":
                grid.mark_rect(p.x - p.w / 2 - clearance, p.y - p.h / 2 - clearance,
                               p.x + p.w / 2 + clearance, p.y + p.h / 2 + clearance,
                               p.net)
        tracks, vias, failed = [], [], []
        for net in order:
            ps = sorted(nets[net], key=lambda p: (p.x, p.y, p.pin))
            got = _route_one(grid, net, ps)
            if got is None:
                failed.append(net)
            else:
                tracks.extend(got[0])
                vias.extend(got[1])
        res = RouteResult(tracks=tracks, vias=vias, unrouted=sorted(failed))
        if best is None or len(res.unrouted) < len(best.unrouted):
            best = res
        if not res.unrouted:
            return res
    return best or RouteResult(unrouted=sorted(nets))
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_router.py -v`
Expected: 4 passed

- [ ] **Step 5: Commit**

```bash
git add hwagent/pcbgen/router.py tests/test_router.py
git commit -m "feat(pcbgen): 2-layer grid A* maze router"
```

---

### Task 7: Route emission, GND pour, editor-autorouter fallback

**Files:**
- Modify: `hwagent/pcbgen/emit.py`
- Modify: `hwagent/pcbgen/writer.py`
- Test: `tests/test_pcb_route_emit.py`

**Interfaces:**
- Consumes: `RouteResult`, `Track`, `Via`, `Placement`
- Produces: `emit_routes_js(route_result, board_doc, pour=True) -> str`; `emit_editor_autoroute_js(board_doc) -> str`; `route_and_emit(adapter, eda, board_doc, pads, netlist, allow_editor_fallback=True) -> dict` returning `{tracks, vias, rats, used_editor_fallback, unrouted}`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_pcb_route_emit.py
import shutil
from pathlib import Path

import pytest

from hwagent.circuits import build as build_circuit
from hwagent.netlist import build as build_netlist
from hwagent.parts.catalog import Catalog
from hwagent.parts.selector import select
from hwagent.pcbgen.emit import emit_editor_autoroute_js, emit_routes_js
from hwagent.pcbgen.router import Track, Via, RouteResult
from hwagent.planner.rules_fallback import plan

ROOT = Path(__file__).resolve().parents[1]
CAT = Catalog.load(ROOT / "hardware-knowledge/parts/catalog.json")


def test_emit_routes_js():
    spec = plan("555 呼吸灯")
    design = build_circuit("ne555_blinker_v1", spec)
    sel = select(design.parts, CAT)
    board = build_netlist(spec, design, sel, CAT).board_doc
    r = RouteResult(tracks=[Track("CAP", 1, 0, 0, 100, 0, 10)],
                    vias=[Via("CAP", 100, 0)])
    js = emit_routes_js(r, board)
    assert "pcb_PrimitiveLine.create" in js
    assert "pcb_PrimitiveVia.create" in js
    assert "pcb_PrimitivePour.create" in js


def test_emit_editor_autoroute_js():
    spec = plan("555 呼吸灯")
    design = build_circuit("ne555_blinker_v1", spec)
    sel = select(design.parts, CAT)
    board = build_netlist(spec, design, sel, CAT).board_doc
    js = emit_editor_autoroute_js(board)
    assert "startAutoRouting" in js
    assert "getRatlines" in js


@pytest.mark.skipif(shutil.which("lceda-pro") is None,
                    reason="嘉立创EDA CLI 未安装")
def test_route_and_emit_live(tmp_path):
    from hwagent.eda.lceda import LcedaAdapter
    from hwagent.eda.parts import resolve_parts
    from hwagent.eda.project import scaffold
    from hwagent.pcbgen.placer import place
    from hwagent.pcbgen.writer import route_and_emit, write_pcb

    spec = plan("555 呼吸灯")
    design = build_circuit("ne555_blinker_v1", spec)
    sel = select(design.parts, CAT)
    built = build_netlist(spec, design, sel, CAT)
    board = built.board_doc
    adapter = LcedaAdapter()
    eda = scaffold(adapter, tmp_path, "hwagent-route-live")
    try:
        runtime = resolve_parts(adapter, eda.session,
                                [i["lcsc"] for i in board["instances"].values()])
        placements = place(board, CAT)
        placed = write_pcb(adapter, eda, board, placements, runtime)
        out = route_and_emit(adapter, eda, board, placed["pads"], built.netlist_doc)
        assert out["rats"] == []
        assert out["unrouted"] == []
    finally:
        eda.close(adapter)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_pcb_route_emit.py -v`
Expected: FAIL with `ImportError: cannot import name 'emit_routes_js'`

- [ ] **Step 3: Implement route emission, pour, and fallback**

```python
# hwagent/pcbgen/emit.py  (append)
from ..eda.base import mm_to_mil

ROUTES_TEMPLATE = r"""
const JOB = __JOB__;
const res = { tracks: 0, vias: 0, errors: [], rats: [] };
const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
const pcb = pcbs[0];
const tab = await eda.dmt_EditorControl.openDocument(pcb.uuid);
if (tab) { await eda.dmt_EditorControl.waitForDocumentReady(tab, 60000);
           await eda.dmt_EditorControl.activateDocument(tab); }
await new Promise(r => eda.sys_Timer.setTimeoutTimer('rt0', 1000, r));
for (const t of JOB.tracks) {
  const l = await eda.pcb_PrimitiveLine.create(
    t.net, t.layer, t.x1, t.y1, t.x2, t.y2, t.width, false);
  l ? res.tracks++ : res.errors.push('line ' + t.net);
}
for (const v of JOB.vias) {
  const x = await eda.pcb_PrimitiveVia.create(v.net, v.x, v.y, v.hole,
                                              v.diameter, 0, null, null, false);
  x ? res.vias++ : res.errors.push('via ' + v.net);
}
if (JOB.pour) {
  const o = JOB.outline;
  const poly = o.shape === 'circle'
    ? eda.pcb_MathPolygon.createPolygon(['CIRCLE', 0, 0, o.radius_mil])
    : eda.pcb_MathPolygon.createPolygon(['R', -o.width_mil / 2, -o.height_mil / 2,
                                        o.width_mil, o.height_mil, 0, 0]);
  await eda.pcb_PrimitivePour.create('GND', 1, poly, 'solid', false,
                                     'GND-Top', 0, 10, false);
  await eda.pcb_PrimitivePour.create('GND', 2, poly, 'solid', false,
                                     'GND-Bottom', 0, 10, false);
  await eda.pcb_PrimitivePour.rebuildAllCopperRegions();
}
await eda.pcb_Document.save();
await new Promise(r => eda.sys_Timer.setTimeoutTimer('rt1', 4000, r));
const rats = await eda.pcb_Document.getRatlines();
res.rats = (rats.items || []).map(r => r.net);
return res;
"""

AUTOROUTE_TEMPLATE = r"""
const JOB = __JOB__;
const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
const pcb = pcbs[0];
const tab = await eda.dmt_EditorControl.openDocument(pcb.uuid);
if (tab) { await eda.dmt_EditorControl.waitForDocumentReady(tab, 60000);
           await eda.dmt_EditorControl.activateDocument(tab); }
await new Promise(r => eda.sys_Timer.setTimeoutTimer('ar0', 1000, r));
const job = await eda.pcb_Document.startAutoRouting({
  optimization: 'ULTRA_FAST',
  existingPrimitiveMode: 'REMOVE',
  engineConfig: {
    layers: [{ id: 1, dir: 'V' }, { id: 2, dir: 'H' }],
    classes: JOB.classes
  }
});
await new Promise(r => eda.sys_Timer.setTimeoutTimer('ar1', 15000, r));
const o = JOB.outline;
const poly = o.shape === 'circle'
  ? eda.pcb_MathPolygon.createPolygon(['CIRCLE', 0, 0, o.radius_mil])
  : eda.pcb_MathPolygon.createPolygon(['R', -o.width_mil / 2, -o.height_mil / 2,
                                      o.width_mil, o.height_mil, 0, 0]);
await eda.pcb_PrimitivePour.create('GND', 1, poly, 'solid', false,
                                   'GND-Top', 0, 10, false);
await eda.pcb_PrimitivePour.create('GND', 2, poly, 'solid', false,
                                   'GND-Bottom', 0, 10, false);
await eda.pcb_PrimitivePour.rebuildAllCopperRegions();
await eda.pcb_Document.save();
const rats = await eda.pcb_Document.getRatlines();
return { jobId: job && job.jobId, rats: (rats.items || []).map(r => r.net) };
"""


def _outline_job(board_doc: dict) -> dict:
    o = board_doc["board"]["outline"]
    if o.get("shape") == "circle":
        return {"shape": "circle",
                "radius_mil": mm_to_mil(o.get("diameter_mm", 45) / 2)}
    return {"shape": "rect", "width_mil": mm_to_mil(o["width_mm"]),
            "height_mil": mm_to_mil(o["height_mm"])}


def emit_routes_js(route_result, board_doc: dict, pour: bool = True) -> str:
    job = {"outline": _outline_job(board_doc), "pour": pour,
           "tracks": [t.__dict__ for t in route_result.tracks],
           "vias": [v.__dict__ for v in route_result.vias]}
    return ROUTES_TEMPLATE.replace("__JOB__", json.dumps(job, ensure_ascii=False))


def emit_editor_autoroute_js(board_doc: dict) -> str:
    power = {"name": "PWR", "width": 32, "priority": 20,
             "nets": ["+5V", "GND"]}
    signals = [n for n, members in (board_doc.get("nets") or {}).items()
               if n not in ("+5V", "GND")]
    classes = [power, {"name": "SIG", "width": 10, "priority": 10,
                       "nets": signals}]
    job = {"classes": classes, "outline": _outline_job(board_doc)}
    return AUTOROUTE_TEMPLATE.replace("__JOB__", json.dumps(job, ensure_ascii=False))
```

```python
# hwagent/pcbgen/writer.py  (append)
from .emit import emit_editor_autoroute_js, emit_routes_js
from .router import route


def route_and_emit(adapter, eda, board_doc: dict, pads: list[dict],
                   netlist: dict, allow_editor_fallback: bool = True) -> dict:
    from .router import PadInfo
    pinfos = [PadInfo(p["ref"], p["pin"], p["x"], p["y"], p["w"], p["h"],
                      p["net"], p.get("layer", 1)) for p in pads]
    result = route(board_doc, pinfos, netlist)
    rats: list[str] = []
    used_fallback = False
    if result.unrouted and allow_editor_fallback:
        out = adapter.invoke(eda.session, emit_editor_autoroute_js(board_doc),
                             timeout_ms=300_000)
        rats = out.get("rats") or []
        used_fallback = True
        result.used_editor_fallback = True
        if not rats:
            result.unrouted = []
    else:
        out = adapter.invoke(eda.session, emit_routes_js(result, board_doc),
                             timeout_ms=300_000)
        rats = out.get("rats") or []
        result.unrouted = sorted(set(result.unrouted) | set(rats))
    return {"tracks": len(result.tracks), "vias": len(result.vias),
            "rats": rats, "unrouted": result.unrouted,
            "used_editor_fallback": used_fallback}
```

> **Implementation note:** `result.unrouted` after a successful own-route must be empty; a GND-only ratline after pour means the pour did not connect all GND pads — report it honestly, do not hide it.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_pcb_route_emit.py -v`
Expected: 2 passed, 1 skipped (or 3 passed live)

- [ ] **Step 5: Commit**

```bash
git add hwagent/pcbgen tests/test_pcb_route_emit.py
git commit -m "feat(pcbgen): track/via emission, GND pour, autorouter fallback"
```

---

### Task 8: EDA verification checks + verify/report integration

**Files:**
- Create: `hwagent/eda/checks.py`
- Modify: `hwagent/verify/loop.py`
- Test: `tests/test_eda_checks.py`

**Interfaces:**
- Consumes: `EdaProject`, `EdaAdapter`, `EdaCheckResult`, `board_doc`
- Produces: `run_eda_checks(adapter, eda, board_doc) -> list[EdaCheckResult]`; `verify_project(..., adapter=None, eda_project=None)`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_eda_checks.py
import shutil
from pathlib import Path

import pytest

from hwagent.eda.base import EdaCheckResult
from hwagent.eda.checks import run_eda_checks


def test_run_eda_checks_fake():
    class Fake:
        def __init__(self):
            self.available = True
        def invoke(self, session, js, timeout_ms=120000):
            return {
                "erc_ok": True, "erc_rules": [], "erc_count": 0,
                "drc_ok": True, "drc_count": 0, "drc_details": [],
                "dfm_ok": None, "dfm_error": "private build only",
                "rats": [],
                "pads": {"U1": {"1": "GND", "2": "+5V"}},
            }

    class Eda:
        session = "s1"

    board = {"instances": {"U1": {}},
             "nets": {"GND": ["U1.1"], "+5V": ["U1.2"]}}
    checks = run_eda_checks(Fake(), Eda(), board)
    names = {c.name: c for c in checks}
    assert names["eda_erc"].status() == "pass"
    assert names["eda_drc"].status() == "pass"
    assert names["eda_dfm"].status() == "unverified"
    assert names["eda_netlist_compare"].status() == "pass"
    assert names["eda_ratlines"].status() == "pass"


def test_netlist_mismatch_fails():
    class Fake:
        available = True
        def invoke(self, *a, **k):
            return {"erc_ok": True, "erc_rules": [], "erc_count": 0,
                    "drc_ok": True, "drc_count": 0, "drc_details": [],
                    "dfm_ok": None, "dfm_error": "private",
                    "rats": [], "pads": {"U1": {"1": "+5V", "2": "GND"}}}

    class Eda:
        session = "s1"

    board = {"instances": {"U1": {}},
             "nets": {"GND": ["U1.1"], "+5V": ["U1.2"]}}
    checks = run_eda_checks(Fake(), Eda(), board)
    assert {c.name: c for c in checks}["eda_netlist_compare"].status() == "fail"


@pytest.mark.skipif(shutil.which("lceda-pro") is None,
                    reason="嘉立创EDA CLI 未安装")
def test_eda_checks_live():
    """Full editor checks are exercised by tests/test_eda_e2e.py."""
    pytest.skip("covered by tests/test_eda_e2e.py")
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_eda_checks.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'hwagent.eda.checks'`

- [ ] **Step 3: Implement checks and integration**

```python
# hwagent/eda/checks.py
"""Editor verdicts: ERC, DRC, DFM, netlist comparison, ratlines."""
from __future__ import annotations

import json

from .base import EdaCheckResult

CHECK_JS = r"""
const res = { erc_ok: null, erc_rules: [], erc_count: 0,
              drc_ok: null, drc_count: 0, drc_details: [],
              dfm_ok: null, dfm_error: null, rats: [], pads: {}, errors: [] };
try {
  const schs = await eda.dmt_Schematic.getAllSchematicsInfo();
  const sch = schs[0];
  const tab = await eda.dmt_EditorControl.openDocument(sch.page[0].uuid);
  if (tab) { await eda.dmt_EditorControl.waitForDocumentReady(tab, 60000);
             await eda.dmt_EditorControl.activateDocument(tab); }
  res.erc_ok = await eda.sch_Drc.check(true, false, false);
  const details = await eda.sch_Drc.check(true, false, true);
  res.erc_count = Array.isArray(details) ? details.length : 0;
  res.erc_rules = Array.isArray(details)
    ? [...new Set(details.map(v => v.rule))] : [];
} catch (e) { res.errors.push('erc: ' + String(e).slice(0, 160)); }
try {
  const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
  const pcb = pcbs[0];
  const tab = await eda.dmt_EditorControl.openDocument(pcb.uuid);
  if (tab) { await eda.dmt_EditorControl.waitForDocumentReady(tab, 60000);
             await eda.dmt_EditorControl.activateDocument(tab); }
  res.drc_ok = await eda.pcb_Drc.check(true, false, false);
  const details = await eda.pcb_Drc.check(true, false, true);
  let count = 0;
  for (const cat of (details || [])) {
    for (const grp of (cat.list || [])) {
      for (const e of (grp.list || [])) {
        count++;
        if (res.drc_details.length < 40) res.drc_details.push({
          group: grp.name, type: e.errorType, net: e.net });
      }
    }
  }
  res.drc_count = count;
  const rats = await eda.pcb_Document.getRatlines();
  res.rats = (rats.items || []).map(r => r.net);
  const ids = await eda.pcb_PrimitiveComponent.getAllPrimitiveId();
  for (const id of (ids || [])) {
    const c = await eda.pcb_PrimitiveComponent.get(id);
    const ref = c.getState_Designator();
    const pins = await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(id);
    res.pads[ref] = {};
    for (const p of (pins || [])) {
      res.pads[ref][String(p.getState_PadNumber())] = p.getState_Net();
    }
  }
  try {
    const dfm = await eda.pcb_Dfm.checkDfm({});
    res.dfm_ok = !(dfm && dfm.issues && dfm.issues.length);
  } catch (e) { res.dfm_error = String(e).slice(0, 160); }
} catch (e) { res.errors.push('drc: ' + String(e).slice(0, 160)); }
return res;
"""


def _expected_pads(board_doc: dict) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for net, members in (board_doc.get("nets") or {}).items():
        for m in members:
            ref, pin = m.split(".", 1)
            out.setdefault(ref, {})[pin] = net
    return out


def run_eda_checks(adapter, eda, board_doc: dict) -> list[EdaCheckResult]:
    raw = adapter.invoke(eda.session, CHECK_JS, timeout_ms=300_000)
    checks: list[EdaCheckResult] = []
    checks.append(EdaCheckResult("eda_erc", bool(raw.get("erc_ok")),
                                 [{"rules": raw.get("erc_rules") or [],
                                   "count": raw.get("erc_count", 0)}]))
    checks.append(EdaCheckResult("eda_drc", bool(raw.get("drc_ok")),
                                 raw.get("drc_details") or []))
    if raw.get("dfm_ok") is None:
        checks.append(EdaCheckResult("eda_dfm", None,
                                     [{"reason": raw.get("dfm_error") or "DFM 不可用"}]))
    else:
        checks.append(EdaCheckResult("eda_dfm", bool(raw["dfm_ok"])))
    expected = _expected_pads(board_doc)
    actual = raw.get("pads") or {}
    mismatches = []
    for ref, pins in expected.items():
        for pin, net in pins.items():
            got = (actual.get(ref) or {}).get(pin)
            if got != net:
                mismatches.append({"ref": ref, "pin": pin,
                                   "expected": net, "actual": got})
    checks.append(EdaCheckResult("eda_netlist_compare", not mismatches,
                                 mismatches[:20]))
    checks.append(EdaCheckResult("eda_ratlines", not raw.get("rats"),
                                 [{"rats": raw.get("rats") or []}]))
    return checks
```

```python
# hwagent/verify/loop.py  (modify verify_project)
# Add parameters and, after the offline loop computes `passed`, run EDA checks:
def verify_project(project, rules_paths, catalog, selection=None, adapter=None,
                   eda_project=None, max_rounds=3):
    # ... existing offline loop unchanged; capture `result` before returning ...
    # Then:
    if adapter is not None and eda_project is not None:
        from ..eda.checks import run_eda_checks
        eda_checks = run_eda_checks(adapter, eda_project, project.read_doc("board"))
        for c in eda_checks:
            result.checks.append(CheckResult(c.name, c.status(), c.details))
            if c.status() == "fail":
                result.passed = False
            if c.status() == "unverified":
                if c.name not in result.unverified:
                    result.unverified.append(c.name)
            else:
                result.unverified = [u for u in result.unverified
                                     if not u.startswith(c.name.replace("eda_", "").upper())]
        result.complete = not result.unverified
    return result
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_eda_checks.py -v`
Expected: 3 passed (live test skipped by design)

- [ ] **Step 5: Commit**

```bash
git add hwagent/eda/checks.py hwagent/verify/loop.py tests/test_eda_checks.py
git commit -m "feat(eda): ERC/DRC/DFM/netlist/ratline checks in verify"
```

---

### Task 9: Artifact export + `export` CLI

**Files:**
- Create: `hwagent/eda/export.py`
- Modify: `hwagent/cli.py`
- Test: `tests/test_eda_export.py`

**Interfaces:**
- Consumes: `EdaProject`, `EdaAdapter`
- Produces: `export_all(adapter, eda, project_root) -> dict`; CLI `export projects/x --all [--netlist protel] [--json]`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_eda_export.py
import shutil
from pathlib import Path

import pytest

from hwagent.eda.export import EXPORT_JS, export_all


def test_export_js_contains_required_files():
    assert "getGerberFile" in EXPORT_JS
    assert "getBomFile" in EXPORT_JS
    assert "getPickAndPlaceFile" in EXPORT_JS
    assert "get3DFile" in EXPORT_JS
    assert "saveFileToFileSystem" in EXPORT_JS


@pytest.mark.skipif(shutil.which("lceda-pro") is None,
                    reason="嘉立创EDA CLI 未安装")
def test_export_live(tmp_path):
    pytest.skip("covered by tests/test_eda_e2e.py")
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_eda_export.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'hwagent.eda.export'`

- [ ] **Step 3: Implement export**

```python
# hwagent/eda/export.py
"""Manufacturing export via the editor; outputs land in the project workspace."""
from __future__ import annotations

import json
from pathlib import Path

EXPORT_JS = r"""
const DIRS = __DIRS__;
const res = { saved: [], errors: [] };
async function save(blob, dir, name) {
  if (!blob) { res.errors.push(name + ': no data'); return; }
  const ok = await eda.sys_FileSystem.saveFileToFileSystem(dir + '/', blob, name);
  ok ? res.saved.push({ name, size: blob.size }) : res.errors.push(name + ': save failed');
}
const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
const pcb = pcbs[0];
const tab = await eda.dmt_EditorControl.openDocument(pcb.uuid);
if (tab) { await eda.dmt_EditorControl.waitForDocumentReady(tab, 60000);
           await eda.dmt_EditorControl.activateDocument(tab); }
await new Promise(r => eda.sys_Timer.setTimeoutTimer('ex0', 1500, r));
try { await save(await eda.pcb_ManufactureData.getGerberFile('gerber'),
                 DIRS.gerber, 'gerber.zip'); }
catch (e) { res.errors.push('gerber: ' + String(e).slice(0, 120)); }
try { await save(await eda.pcb_ManufactureData.getBomFile('bom', 'xlsx'),
                 DIRS.bom, 'bom.xlsx'); }
catch (e) { res.errors.push('bom: ' + String(e).slice(0, 120)); }
try { await save(await eda.pcb_ManufactureData.getPickAndPlaceFile('pnp', 'xlsx', 'mm'),
                 DIRS.bom, 'pick-and-place.xlsx'); }
catch (e) { res.errors.push('pnp: ' + String(e).slice(0, 120)); }
try { await save(await eda.pcb_ManufactureData.get3DFile(
        '3d', 'step', ['Component Model'], 'Outfit', true),
                 DIRS.gerber, 'board.step'); }
catch (e) { res.errors.push('step: ' + String(e).slice(0, 120)); }
try {
  await eda.dmt_EditorControl.zoomToAllPrimitives(tab);
  await new Promise(r => eda.sys_Timer.setTimeoutTimer('ex1', 1200, r));
  await save(await eda.dmt_EditorControl.getCurrentRenderedAreaImage(tab),
             DIRS.shots, 'pcb-2d.png');
} catch (e) { res.errors.push('pcb2d: ' + String(e).slice(0, 120)); }
return res;
"""


def export_all(adapter, eda, project_root: str | Path) -> dict:
    root = Path(project_root)
    dirs = {"gerber": str((root / "gerber").resolve()),
            "bom": str((root / "bom").resolve()),
            "shots": str((root / "screenshots").resolve())}
    for d in dirs.values():
        Path(d).mkdir(parents=True, exist_ok=True)
    out = adapter.invoke(eda.session, EXPORT_JS.replace(
        "__DIRS__", json.dumps(dirs)), timeout_ms=300_000)
    required = {"gerber.zip", "bom.xlsx", "pick-and-place.xlsx"}
    saved = {s["name"] for s in out.get("saved") or []}
    missing = sorted(required - saved)
    if missing or out.get("errors"):
        raise RuntimeError("导出失败: " + ", ".join(missing + (out.get("errors") or [])))
    return out
```

```python
# hwagent/cli.py  (add export parser + handler; remove "export" from STUB_COMMANDS)
def cmd_export(args) -> int:
    from .eda.export import export_all
    from .eda.lceda import LcedaAdapter
    from .eda.project import EdaProject
    project = Project.load(args.project)
    adapter = LcedaAdapter()
    eda_file = next((project.root / "project.eprj3").glob("*.eprj3"), None) \
        if (project.root / "project.eprj3").exists() else None
    payload = {"command": "export", "eda": False}
    if eda_file and adapter.available:
        session = adapter.open(eda_file)
        try:
            eda = EdaProject(project.root / "project.eprj3", eda_file,
                             "", session, {}, {})
            payload.update(export_all(adapter, eda, project.root))
            payload["eda"] = True
        finally:
            adapter.close(session)
    else:
        from .netlist import to_protel
        netlist = project.read_json("netlist") or {"nets": {}}
        text = to_protel(netlist)
        (project.root / "netlist.protel").write_text(text, encoding="utf-8")
        payload["netlist"] = "netlist.protel"
        payload["unverified"] = ["嘉立创EDA 未安装或无 project.eprj3；仅导出 Protel 网表"]
    _emit(payload, args.json,
          lambda p: print(json.dumps(p, ensure_ascii=False, indent=2)))
    return 0
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_eda_export.py -v`
Expected: 1 passed, 1 skipped

- [ ] **Step 5: Commit**

```bash
git add hwagent/eda/export.py hwagent/cli.py tests/test_eda_export.py
git commit -m "feat(eda): Gerber/BOM/PnP/STEP export + CLI"
```

---

### Task 10: Pipeline `new` integration + live part cache + offline degradation

**Files:**
- Modify: `hwagent/pipeline.py`
- Modify: `hwagent/cli.py`
- Test: `tests/test_pipeline_eda.py`

**Interfaces:**
- Consumes: all EDA modules
- Produces: `create(prompt, out, cfg, adapter=None, use_eda=True, export=True) -> NewResult`; CLI `new --offline/--no-export`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_pipeline_eda.py
from pathlib import Path

from hwagent.config import Config
from hwagent.pipeline import create

ROOT = Path(__file__).resolve().parents[1]
CFG = Config(parts_catalog=str(ROOT / "hardware-knowledge/parts/catalog.json"),
             rules_dir=str(ROOT / "hardware-knowledge/interfaces"))


def test_offline_create_unchanged(tmp_path):
    res = create("555 呼吸灯", tmp_path / "p1", CFG,
                 adapter=None, use_eda=False)
    assert res.verify.passed is True
    assert res.verify.complete is False
    assert not (tmp_path / "p1" / "project.eprj3").exists()


def test_create_with_unavailable_adapter_degrades(tmp_path):
    class Fake:
        available = False
    res = create("555 呼吸灯", tmp_path / "p1", CFG, adapter=Fake(), use_eda=True)
    assert res.verify.passed is True
    assert not (tmp_path / "p1" / "project.eprj3").exists()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_pipeline_eda.py -v`
Expected: FAIL with `TypeError: create() got an unexpected keyword argument 'use_eda'`

- [ ] **Step 3: Wire the pipeline and CLI**

```python
# hwagent/pipeline.py  (signature + EDA block)
from .verify.loop import CheckResult, verify_project


def create(prompt, out_dir, cfg, adapter=None, use_eda=True,
           export_artifacts=True):
    # ... existing offline core through `apply_files` ...
    eda = None
    eda_error = None
    if use_eda:
        from .eda.lceda import LcedaAdapter
        adapter = adapter or LcedaAdapter()
        if adapter.available:
            try:
                from .eda.parts import resolve_parts
                from .eda.project import scaffold
                from .pcbgen.placer import place
                from .pcbgen.writer import route_and_emit, write_pcb
                from .schgen.writer import write_schematic
                eda = scaffold(adapter, project.root, project.name)
                runtime = resolve_parts(adapter, eda.session,
                                        [s.part["lcsc"] for s in selection.parts.values()])
                write_schematic(adapter, eda, built.board_doc, runtime)
                placements = place(built.board_doc, catalog)
                placed = write_pcb(adapter, eda, built.board_doc, placements, runtime)
                route_and_emit(adapter, eda, built.board_doc,
                               placed["pads"], built.netlist_doc)
                project.write_json("parts_cache.json", {
                    "fetched_at": None, "live_checked": True,
                    "parts": {k: v.__dict__ for k, v in runtime.items()}})
            except Exception as e:  # noqa: BLE001 - report, don't fake
                eda_error = str(e)
                if eda is not None:
                    try:
                        eda.close(adapter)
                    except Exception:
                        pass
                eda = None

    result = verify_project(project, [cfg.rules_dir], catalog,
                            selection=selection, adapter=adapter, eda_project=eda)
    if eda_error is not None:
        result.passed = False
        result.checks.append(CheckResult("eda_build", "fail", [eda_error]))
        result.unverified.append("EDA 工程构建失败")
    if export_artifacts and eda is not None:
        try:
            from .eda.export import export_all
            export_all(adapter, eda, project.root)
        except Exception as e:  # noqa: BLE001
            result.passed = False
            result.checks.append(CheckResult("eda_export", "fail", [str(e)]))
    if eda is not None:
        eda.close(adapter)
    # ... existing report/return ...
```

CLI `new` additions:
```python
n.add_argument("--offline", action="store_true")
n.add_argument("--no-export", action="store_true")
# cmd_new:
res = create(args.prompt, args.out, cfg,
             use_eda=not args.offline,
             export_artifacts=not args.no_export)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_pipeline_eda.py tests/test_cli_new.py -v`
Expected: 2 + 4 passed

- [ ] **Step 5: Commit**

```bash
git add hwagent/pipeline.py hwagent/cli.py tests/test_pipeline_eda.py
git commit -m "feat(pipeline): EDA build in new + explicit offline degradation"
```

---

### Task 11: EDA revision (case ②) + E2E + README

**Files:**
- Create: `hwagent/eda/revise.py`
- Modify: `hwagent/revise.py`
- Create: `tests/test_eda_e2e.py`
- Modify: `README.md`
- Test: full suite

**Interfaces:**
- Consumes: `design_map.json`, `EdaProject`, `RuntimePart`, `board_before`, `board_after`
- Produces: `patch_eda(adapter, project_root, board_before, board_after, runtime_parts) -> dict`; `revise(project, prompt, cfg)` uses EDA when `project.eprj3` exists and the adapter is available.

- [ ] **Step 1: Write the failing live E2E tests**

```python
# tests/test_eda_e2e.py
import json
import shutil
from pathlib import Path

import pytest

from hwagent.config import Config
from hwagent.eda.base import EdaCheckResult
from hwagent.pipeline import create

ROOT = Path(__file__).resolve().parents[1]
CFG = Config(parts_catalog=str(ROOT / "hardware-knowledge/parts/catalog.json"),
             rules_dir=str(ROOT / "hardware-knowledge/interfaces"))
pytestmark = pytest.mark.skipif(
    shutil.which("lceda-pro") is None or __import__("os").environ.get("HWAGENT_EDA") == "0",
    reason="嘉立创EDA CLI 未安装或 HWAGENT_EDA=0")


def _status(verify):
    checks = {c["name"]: c["status"] for c in verify.to_dict()["checks"]}
    return checks


def test_case1_555_full_eda(tmp_path):
    res = create("5V USB 555 呼吸灯，板子 30x20mm，成本 10 元",
                 tmp_path / "blink1", CFG, use_eda=True)
    assert res.verify.passed is True
    assert (tmp_path / "blink1" / "project.eprj3").exists()
    st = _status(res.verify)
    assert st["eda_erc"] == "pass"
    assert st["eda_drc"] == "pass"
    assert st["eda_netlist_compare"] == "pass"
    assert st["eda_ratlines"] == "pass"
    for name in ("gerber.zip", "bom.xlsx", "pick-and-place.xlsx"):
        assert any(p.name == name for p in (tmp_path / "blink1").rglob(name))


def test_case3_ch340n_full_eda(tmp_path):
    res = create("USB Type-C转串口模块，用CH340N，带电源指示灯和TX/RX指示灯",
                 tmp_path / "u2s1", CFG, use_eda=True)
    assert res.verify.passed is True
    assert (tmp_path / "u2s1" / "project.eprj3").exists()
    st = _status(res.verify)
    assert st["eda_erc"] == "pass" and st["eda_drc"] == "pass"


def test_case2_revise_eda(tmp_path):
    from hwagent.revise import revise
    res = create("555 呼吸灯", tmp_path / "blink1", CFG, use_eda=True)
    out = revise(res.project, "LED换成RGB三色，并增加停止/启动按键", CFG)
    assert out.verify.passed is True
    st = {c["name"]: c["status"] for c in out.verify.to_dict()["checks"]}
    assert st.get("eda_erc") == "pass"
    assert st.get("eda_drc") == "pass"
    board = res.project.read_doc("board")
    assert {"D2", "SW2", "R13"} <= set(board["instances"])
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_eda_e2e.py -v`
Expected: FAIL (EDA revision / full pipeline not wired)

- [ ] **Step 3: Implement targeted EDA revision**

```python
# hwagent/eda/revise.py
"""Patch an existing .eprj3 for additive revision + changed pin nets.

The schematic map (design_map.json) records primitive IDs for every stub and
label/flag; we remove only the affected entries and add the new ones.
"""
from __future__ import annotations

import json
from pathlib import Path

PATCH_JS = r"""
const JOB = __JOB__;
const projectId = (await eda.dmt_Project.getCurrentProjectInfo()).uuid;
const schs = await eda.dmt_Schematic.getAllSchematicsInfo();
const sch = schs[0];
const page = sch.page[0];
const identity = { projectId, schematicName: sch.name, pageName: page.name };
const res = { removed: 0, added: 0, errors: [], map: [] };
for (const e of JOB.remove) {
  try {
    if (e.wireId) await eda.sch_SourcePrimitiveWire.remove({ ...identity, primitiveId: e.wireId });
    if (e.labelId) await eda.sch_SourcePrimitiveAttribute.removeNetLabel({
      ...identity, primitiveId: e.labelId, net: e.net });
    if (e.flagId) await eda.sch_SourcePrimitiveComponent.removeNetFlag({
      ...identity, primitiveId: e.flagId });
    res.removed++;
  } catch (err) { res.errors.push('remove ' + e.ref + '.' + e.pin + ': ' + String(err).slice(0, 100)); }
}
async function addStub(identity, ref, componentId, pin, net) {
  const g = await eda.sch_SourcePin.getGeometry({ ...identity, primitiveId: componentId });
  const pg = (g.value || []).find(x => String(x.pinNumber) === String(pin));
  if (!pg) return null;
  const dx = pg.side === 'left' ? -1 : pg.side === 'right' ? 1 : 0;
  const dy = pg.side === 'bottom' ? -1 : pg.side === 'top' ? 1 : 0;
  const ex = pg.x + dx * 24, ey = pg.y + dy * 24;
  const w = await eda.sch_SourcePrimitiveWire.add({ ...identity,
    line: [[pg.x, pg.y], [ex, ey]], net });
  const entry = { ref, pin, net, componentId,
                  wireId: (w.value || {}).primitiveId };
  if (net === 'GND' && dy === -1) {
    const f = await eda.sch_SourcePrimitiveComponent.addNetFlag({
      ...identity, type: 'Ground', net, x: ex, y: ey });
    entry.flagId = (f.value || {}).primitiveId;
  } else if (net === '+5V' && dy === 1) {
    const f = await eda.sch_SourcePrimitiveComponent.addNetFlag({
      ...identity, type: 'Power', net, x: ex, y: ey });
    entry.flagId = (f.value || {}).primitiveId;
  } else {
    const l = await eda.sch_SourcePrimitiveAttribute.addNetLabel({
      ...identity, net, x: ex, y: ey });
    entry.labelId = (l.value || {}).primitiveId;
  }
  return entry;
}
for (const c of (JOB.changed || [])) {
  const entry = await addStub(identity, c.ref, c.componentId, c.pin, c.net);
  if (entry) { res.map.push(entry); res.added++; }
  else res.errors.push('changed pin ' + c.ref + '.' + c.pin);
}
for (const p of JOB.add) {
  const r = await eda.sch_SourcePrimitiveComponent.add({
    ...identity, libraryUuid: p.libraryUuid, name: p.symbolName,
    x: p.x, y: p.y, designator: p.ref, rotation: 0 });
  if (!r.ok) { res.errors.push('add ' + p.ref); continue; }
  const componentId = r.value.primitiveId;
  for (const [pin, net] of Object.entries(p.pins)) {
    const entry = await addStub(identity, p.ref, componentId, pin, net);
    if (entry) { res.map.push(entry); res.added++; }
    else res.errors.push('pin ' + p.ref + '.' + pin);
  }
}
await eda.sch_SourceDocument.waitForPersistReady({ projectId }).catch(() => {});
await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 60000 }).catch(() => {});
return res;
"""

PCB_ADD_JS = r"""
const JOB = __JOB__;
const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
const pcb = pcbs[0];
const tab = await eda.dmt_EditorControl.openDocument(pcb.uuid);
if (tab) { await eda.dmt_EditorControl.waitForDocumentReady(tab, 60000);
           await eda.dmt_EditorControl.activateDocument(tab); }
const res = { added: 0, errors: [], pads: [] };
for (const p of JOB.parts) {
  const c = await eda.pcb_PrimitiveComponent.create(
    { libraryUuid: p.libraryUuid, uuid: p.deviceUuid }, 1, p.x, p.y, 0, false);
  if (!c) { res.errors.push('create ' + p.ref); continue; }
  c.setState_Designator(p.ref); await c.done();
  const pins = await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(c.getState_PrimitiveId());
  for (const pin of (pins || [])) {
    const num = pin.getState_PadNumber();
    const net = (p.pins || {})[num] || '';
    if (!net) continue;
    await eda.pcb_PrimitivePad.modify(pin.getState_PrimitiveId(), { net });
    const pad = await eda.pcb_PrimitivePad.get(pin.getState_PrimitiveId());
    let w = 40, h = 40, shape = pad.getState_Pad ? pad.getState_Pad() : null;
    if (Array.isArray(shape) && shape[0] === 'RECT') { w = shape[1]; h = shape[2]; }
    res.pads.push({ ref: p.ref, pin: String(num), x: pad.getState_X(),
                    y: pad.getState_Y(), w, h, net, layer: 1 });
  }
  res.added++;
}
await eda.pcb_Document.save();
return res;
"""


def _pins_of(board: dict, ref: str) -> dict[str, str]:
    out = {}
    for net, members in board.get("nets", {}).items():
        for m in members:
            r, pin = m.split(".", 1)
            if r == ref:
                out[pin] = net
    return out


def patch_eda(adapter, project_root: Path, eda, board_before: dict,
              board_after: dict, runtime_parts: dict, catalog=None) -> dict:
    from ..fsutil import atomic_write_text
    from ..pcbgen.emit import emit_editor_autoroute_js
    from ..pcbgen.placer import place

    added = sorted(set(board_after["instances"]) - set(board_before["instances"]))
    changed = []
    refs = set(board_before.get("nets", {})) | set(board_after.get("nets", {}))
    refs |= set(board_before.get("instances", {})) | set(board_after.get("instances", {}))
    for ref in sorted(refs):
        before = _pins_of(board_before, ref)
        after = _pins_of(board_after, ref)
        for pin, net in after.items():
            if before.get(pin) != net:
                changed.append((ref, pin, net))

    map_path = project_root / "design_map.json"
    old_map = json.loads(map_path.read_text()) if map_path.exists() else []
    by_pin = {(e["ref"], e["pin"]): e for e in old_map}
    remove = [by_pin[(r, p_)] for r, p_, _ in changed if (r, p_) in by_pin]
    changed_job = []
    for ref, pin, net in changed:
        e = by_pin.get((ref, pin))
        if e and e.get("componentId"):
            changed_job.append({"ref": ref, "pin": pin, "net": net,
                                "componentId": e["componentId"]})

    add = []
    for i, ref in enumerate(added):
        inst = board_after["instances"][ref]
        rp = runtime_parts[inst["lcsc"]]
        lib = getattr(rp, "library_uuid", None) or rp["library_uuid"]
        sym = getattr(rp, "symbol_name", None) or rp["symbol_name"]
        add.append({"ref": ref, "libraryUuid": lib, "symbolName": sym,
                    "x": (i % 4) * 460, "y": -1200 - (i // 4) * 380,
                    "pins": _pins_of(board_after, ref)})
    js = PATCH_JS.replace("__JOB__", json.dumps(
        {"remove": remove, "changed": changed_job, "add": add},
        ensure_ascii=False))
    out = adapter.invoke(eda.session, js, timeout_ms=240_000)
    if out.get("errors"):
        raise RuntimeError("增量原理图补丁失败: " + "; ".join(out["errors"][:5]))
    removed_keys = {(r, p_) for r, p_, _ in changed}
    new_map = [e for e in old_map
               if (e["ref"], e["pin"]) not in removed_keys] + (out.get("map") or [])
    atomic_write_text(map_path, json.dumps(new_map, ensure_ascii=False, indent=2))

    # New PCB components: reuse deterministic placement for the new refs only.
    positions = place(board_after, catalog) if catalog is not None else {}
    parts = []
    for ref in added:
        inst = board_after["instances"][ref]
        rp = runtime_parts[inst["lcsc"]]
        lib = getattr(rp, "library_uuid", None) or rp["library_uuid"]
        dev = getattr(rp, "device_uuid", None) or rp["device_uuid"]
        pos = positions.get(ref)
        parts.append({"ref": ref, "x": pos.x if pos else 0,
                      "y": pos.y if pos else 0,
                      "libraryUuid": lib, "deviceUuid": dev,
                      "pins": _pins_of(board_after, ref)})
    pout = adapter.invoke(eda.session, PCB_ADD_JS.replace(
        "__JOB__", json.dumps({"parts": parts}, ensure_ascii=False)),
        timeout_ms=180_000)
    if pout.get("errors"):
        raise RuntimeError("增量 PCB 补丁失败: " + "; ".join(pout["errors"][:5]))
    # Incremental nets are routed by the editor; recorded as a fallback.
    out2 = adapter.invoke(eda.session, emit_editor_autoroute_js(board_after),
                          timeout_ms=300_000)
    return {"schematic": out, "pcb": pout, "autoroute": out2,
            "rats": out2.get("rats") or []}


> **Implementation note:** the revision patch uses the editor autorouter for the incremental net set because the existing board is a placed, routed artifact the Python router cannot reconstruct cheaply. The report must record `used_editor_fallback: true` for this revision. The additive schematic patch is still deterministic and ID-targeted.

```python
# hwagent/revise.py
# 1) Capture the pre-change board BEFORE applying the offline mutations:
old_board = copy.deepcopy(board)

# 2) After the offline verify/report, patch the existing .eprj3:
if (project.root / "project.eprj3").exists():
    from .eda.lceda import LcedaAdapter
    from .eda.revise import patch_eda
    from .eda.parts import resolve_parts
    from .verify.loop import CheckResult
    adapter = LcedaAdapter()
    if adapter.available:
        eda_file = next((project.root / "project.eprj3").glob("*.eprj3"), None)
        if eda_file:
            session = adapter.open(eda_file)
            try:
                from .eda.project import EdaProject
                eda = EdaProject(project.root / "project.eprj3", eda_file,
                                 "", session, {}, {})
                runtime = resolve_parts(adapter, session,
                                        [i["lcsc"] for i in board["instances"].values()])
                patch = patch_eda(adapter, project.root, eda,
                                  old_board, board, runtime, catalog=catalog)
                from .eda.checks import run_eda_checks
                for c in run_eda_checks(adapter, eda, board):
                    result.checks.append(CheckResult(c.name, c.status(), c.details))
                    if c.status() == "fail":
                        result.passed = False
                result.repairs.append({"kind": "eda_revision",
                                       "used_editor_fallback": True,
                                       "rats": patch.get("rats")})
                if result.passed:
                    from .eda.export import export_all
                    export_all(adapter, eda, project.root)
            finally:
                adapter.close(session)

README: replace the Slice 2A boundary section with a Slice 2B section:
- `hwagent new ...` now creates `projects/x/project.eprj3/`, writes schematic/PCB, runs ERC/DRC, exports `gerber/`, `bom/`, `screenshots/` when `lceda-pro` is available.
- `--offline` keeps the deterministic core only.
- Case ② revision patches the existing project; EDA revision uses the editor autorouter for incremental nets and records it.
- Known limits: DFM only private builds; 3D screenshot unavailable headless; editor autorouter fallback may be used; prices still estimates unless live refresh returns them.

- [ ] **Step 4: Run the E2E suite (with editor) and full regression**

Run: `python -m pytest tests/test_eda_e2e.py -v`
Expected: 3 passed (editor installed)
Run: `python -m pytest -q`
Expected: all offline + EDA tests pass; live skips only when the editor is absent

- [ ] **Step 5: Commit**

```bash
git add hwagent/eda/revise.py hwagent/revise.py tests/test_eda_e2e.py README.md
git commit -m "feat(eda): case-2 revision + full editor E2E + README"
```

---

## Self-Review

**1. Spec coverage**

| Design requirement | Task |
|---|---|
| §4.1 Schematic Writer → PCB Writer → format validate | 2, 3, 5 |
| §5.4 atomic/checkpointed EDA writes | 2 (copy to temp then replace), 10 (pipeline) |
| §5.6 deterministic placer + 2-layer A* router, editor fallback recorded | 4, 6, 7 |
| §5.5 ERC/DRC/DFM/netlist compare/ratlines in verify | 8 |
| §7 CLI `open --headless`, `invoke`, `format validate`, `lib_Device`, exports | 1, 3, 5, 9 |
| F1 end-to-end `.eprj3` + BOM/Gerber | 10, 11 |
| F2 incremental revision on existing project | 11 |
| F10 safety/rollback for EDA writes | 2, 10 |
| Case ①②③ real editor acceptance | 11 |
| Honest boundaries (DFM private, 3D screenshot) | 9, 11, README |

**2. Placeholder scan**

- No `TBD`/`TODO`/“implement later”/“similar to Task N”.
- Every code step shows the actual code.
- The one deliberate approximation is documented: incremental EDA revision uses the editor autorouter and records `used_editor_fallback: true`; the own router remains primary for `new`.

**3. Type consistency**

- `EdaAdapter.invoke(session, js, timeout_ms)` used everywhere.
- `EdaProject(session, schematic, pcb)` and `EdaProject.close(adapter)` used consistently.
- `RuntimePart` fields match `resolve_parts` and schematic/PCB writers.
- `Placement(ref,x,y,rotation,layer)` used by placer/writer.
- `PadInfo(ref,pin,x,y,w,h,net,layer)` used by router/checks.
- `RouteResult(tracks,vias,unrouted,used_editor_fallback)` used by writer/emit.
- `run_eda_checks(adapter, eda, board_doc)` returns `EdaCheckResult`, appended to `VerifyResult.checks` with `status()`.

**4. Known risks**

- The editor autorouter job is asynchronous; the fallback uses a fixed 15 s wait. If the board is large, raise the wait; the plan reports ratlines honestly.
- DFM is private-build-only in this CLI; it must remain `unverified`, never falsely pass.
- The A* router is deterministic but may leave ratlines on dense boards; the fallback exists and is recorded.
- EDA tests are integration tests and can be slow; they skip when the CLI is absent.

---

## Execution Handoff

Plan complete and saved to `docs/superpowers/plans/2026-12-13-slice2b-eda-execution.md`.

Recommended execution: **Subagent-Driven** — fresh implementer per task, review after each, with live EDA tests gated by `lceda-pro` availability. The controller should run the live E2E tasks on this machine (editor installed) and keep `HWAGENT_EDA=0` for offline CI.


