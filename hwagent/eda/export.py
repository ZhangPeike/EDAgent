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

# (file name, directory key) required for a successful manufacturing export.
REQUIRED_FILES = (
    ("gerber.zip", "gerber"),
    ("bom.xlsx", "bom"),
    ("pick-and-place.xlsx", "bom"),
    ("board.step", "gerber"),
    ("pcb-2d.png", "shots"),
)


def export_all(adapter, eda, project_root: str | Path) -> dict:
    root = Path(project_root)
    dirs = {"gerber": str((root / "gerber").resolve()),
            "bom": str((root / "bom").resolve()),
            "shots": str((root / "screenshots").resolve())}
    for d in dirs.values():
        Path(d).mkdir(parents=True, exist_ok=True)
    out = adapter.invoke(eda.session, EXPORT_JS.replace(
        "__DIRS__", json.dumps(dirs)), timeout_ms=300_000)
    if not isinstance(out, dict):
        raise RuntimeError("导出失败: EDA 返回值不是字典")
    saved = {s.get("name") for s in (out.get("saved") or [])
             if isinstance(s, dict)}
    missing = [name for name, key in REQUIRED_FILES
               if name not in saved or not (Path(dirs[key]) / name).is_file()]
    errors = [str(e) for e in (out.get("errors") or [])]
    if missing or errors:
        raise RuntimeError("导出失败: " + ", ".join(missing + errors))
    return out
