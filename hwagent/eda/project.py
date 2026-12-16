"""Create a fresh .eprj3 in the editor workspace, copy it into the project,
and reopen the copy. The editor workspace original is deleted when possible."""
from __future__ import annotations

import json
import re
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
await new Promise(r => eda.sys_Timer.setTimeoutTimer('s0', 1500, r));
const opened = await eda.dmt_Project.openProject(uuid);
if (!opened) throw new Error('openProject failed');
const ready = await eda.dmt_Project.waitForReady(uuid, 60000);
for (let i = 0; i < 20; i++) {
  const s = await eda.dmt_Schematic.getAllSchematicsInfo();
  const p = await eda.dmt_Pcb.getAllPcbsInfo();
  if (s && s.length && p && p.length) break;
  await new Promise(r => eda.sys_Timer.setTimeoutTimer('pd' + i, 500, r));
}
await new Promise(r => eda.sys_Timer.setTimeoutTimer('settle', 1500, r));
let schs = await eda.dmt_Schematic.getAllSchematicsInfo();
if (!schs || !schs.length) {
  await eda.dmt_Schematic.createSchematic();
  await new Promise(r => eda.sys_Timer.setTimeoutTimer('s1', 1500, r));
}
let pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
if (!pcbs || !pcbs.length) {
  await eda.dmt_Pcb.createPcb();
  await new Promise(r => eda.sys_Timer.setTimeoutTimer('s2', 1500, r));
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
const name = __NAME__;
let current = null;
for (let i = 0; i < 30; i++) {
  current = await eda.dmt_Project.getCurrentProjectInfo().catch(() => null);
  if (current) break;
  await new Promise(r => eda.sys_Timer.setTimeoutTimer('cp' + i, 500, r));
}
if (!current) throw new Error('工程加载超时');
if (current.uuid !== uuid && current.friendlyName !== name) {
  throw new Error('复制工程身份不匹配');
}
await eda.dmt_Project.waitForReady(current.uuid || uuid, 60000).catch(() => false);
let schs = [];
let pcbs = [];
for (let i = 0; i < 20; i++) {
  schs = await eda.dmt_Schematic.getAllSchematicsInfo();
  pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
  if (schs && schs.length && pcbs && pcbs.length) break;
  await new Promise(r => eda.sys_Timer.setTimeoutTimer('cd' + i, 500, r));
}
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
    doc_counts: dict

    def close(self, adapter) -> None:
        adapter.close(self.session)


def _slug(name: str) -> str:
    safe = re.sub(r"[^a-z0-9-]+", "-", name.lower())
    safe = "-".join(x for x in safe.split("-") if x)[:40] or "board"
    return f"hwagent-{safe}-{uuid.uuid4().hex[:8]}"


def _locate(paths: list[str], slug: str) -> Path:
    for raw in paths:
        candidate = Path(raw) / slug
        if (candidate / f"{slug}.eprj3").exists():
            return candidate
    raise EdaError(f"找不到新建工程目录 {slug} in {paths}")


def _docs(payload: dict) -> tuple[dict, dict]:
    if not isinstance(payload, dict):
        raise EdaError("工程文档数据不是字典")
    schs, pcbs = payload.get("schs") or [], payload.get("pcbs") or []
    if not schs or not pcbs:
        raise EdaError("工程缺少原理图或 PCB 文档")
    try:
        s = schs[0]
        page = (s.get("page") or [{}])[0]
        return ({"name": s["name"], "uuid": s["uuid"],
                 "page": {"name": page.get("name", "P1"), "uuid": page.get("uuid")}},
                {"name": pcbs[0]["name"], "uuid": pcbs[0]["uuid"]})
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise EdaError(f"工程文档数据结构异常: {exc}") from exc


def _safe_cleanup(src: Path, roots: list[str], slug: str,
                  target: Path, root: Path) -> bool:
    """Delete the workspace original only when every guard passes.

    Cleanup is advisory: a failure never propagates.
    """
    try:
        if src.name != slug or not slug.startswith("hwagent-"):
            return False
        src_resolved = src.resolve()
        target_resolved = target.resolve()
        root_resolved = root.resolve()
        if not any(src_resolved.is_relative_to(Path(r).resolve()) for r in roots):
            return False
        if src_resolved == root_resolved or target_resolved.is_relative_to(src_resolved):
            return False
        if not target.is_dir() or not any(target.glob("*.eprj3")):
            return False
        shutil.rmtree(src, ignore_errors=True)
        return True
    except Exception:  # noqa: BLE001 - cleanup is best effort
        return False


def scaffold(adapter, project_root: str | Path, name: str) -> EdaProject:
    root = Path(project_root).resolve()
    target = root / "project.eprj3"
    if target.exists():
        raise EdaError(f"{target} 已存在")
    slug = _slug(name)
    roots: list[str] = []
    src = None
    tmp = root / f".project.eprj3.{uuid.uuid4().hex[:6]}"
    bare = adapter.open_bare()
    try:
        payload = adapter.invoke(bare, SCAFFOLD_JS.replace("__NAME__", json.dumps(slug)))
        roots = payload.get("paths") or []
        src = _locate(roots, payload.get("name") or slug)
        try:
            shutil.copytree(src, tmp)
            tmp.replace(target)
        except Exception:
            shutil.rmtree(tmp, ignore_errors=True)
            raise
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
        docs = adapter.invoke(session, COPY_DOCS_JS
                              .replace("__UUID__", json.dumps(payload["uuid"]))
                              .replace("__NAME__", json.dumps(
                                  payload.get("name") or slug)))
        schematic, pcb = _docs(docs)
    except Exception:
        adapter.close(session)
        raise

    # The copy reopened and its docs parsed: now remove the workspace original.
    if src is not None:
        _safe_cleanup(src, roots, slug, target, root)

    doc_counts = {"schematics": len(docs.get("schs") or []),
                  "pcbs": len(docs.get("pcbs") or [])}
    return EdaProject(folder=target, file=file, uuid=payload["uuid"],
                      session=session, schematic=schematic, pcb=pcb,
                      doc_counts=doc_counts)
