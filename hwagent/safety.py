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
    # Targets absent before the transaction: restore() cannot bring these back,
    # so any failure after this point must remove them to match the checkpoint.
    new_targets = [root / rel for rel in files if not (root / rel).exists()]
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
        for path in new_targets:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass  # best effort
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
    root_resolved = root.resolve()
    for rel in manifest["files"]:
        rel_path = Path(rel)
        if rel_path.is_absolute() or ".." in rel_path.parts:
            raise HwagentError(f"manifest 存在非法路径: {rel}")
        if not (root / rel_path).resolve().is_relative_to(root_resolved):
            raise HwagentError(f"manifest 路径超出项目根目录: {rel}")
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
