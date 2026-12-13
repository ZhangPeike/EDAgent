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
await new Promise(r => eda.sys_Timer.setTimeoutTimer('s0', 1500, r));
const opened = await eda.dmt_Project.openProject(uuid);
if (!opened) throw new Error('openProject failed');
const ready = await eda.dmt_Project.waitForReady(uuid, 60000);
await new Promise(r => eda.sys_Timer.setTimeoutTimer('s0b', 2500, r));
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
let current = null;
for (let i = 0; i < 30; i++) {
  current = await eda.dmt_Project.getCurrentProjectInfo().catch(() => null);
  if (current) break;
  await new Promise(r => eda.sys_Timer.setTimeoutTimer('cp' + i, 500, r));
}
if (!current) throw new Error('工程加载超时');
await eda.dmt_Project.waitForReady(current.uuid || uuid, 60000).catch(() => false);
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
    src = None
    copied = False
    bare = adapter.open_bare()
    try:
        payload = adapter.invoke(bare, SCAFFOLD_JS.replace("__NAME__", json.dumps(slug)))
        src = _locate(payload.get("paths") or [], payload.get("name") or slug)
        tmp = root / f".project.eprj3.{uuid.uuid4().hex[:6]}"
        shutil.copytree(src, tmp)
        tmp.replace(target)
        copied = True
        try:
            adapter.invoke(bare, CLEANUP_JS.replace("__UUID__", json.dumps(payload["uuid"])))
        except Exception:  # noqa: BLE001 - cleanup is best effort
            pass
    finally:
        adapter.close(bare)
    if copied and src is not None and src.exists():
        # deleteProject is not supported in offline mode; remove the whole
        # workspace folder after the session is closed, never the copy.
        shutil.rmtree(src, ignore_errors=True)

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
