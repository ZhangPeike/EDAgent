"""Static analysis gate: clang-tidy + cppcheck, 0 error (design §6.3).

Missing tools or an unconfigured build are `unverified`, never a pass.
"""
from __future__ import annotations

import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from ..errors import HwagentError

_TIDY = re.compile(r"^(.+?):(\d+):\d+:\s+(error|warning|note):\s+(.*)$")
_CPPCHECK = re.compile(r"^(.+?):(\d+):(error|warning|performance|portability|style|information):\s*(.*)$")


@dataclass
class StaticCheckResult:
    command: str
    status: str
    passed: bool
    tools: list[dict] = field(default_factory=list)
    diagnostics: list[dict] = field(default_factory=list)
    errors: int = 0
    warnings: int = 0
    unverified: list[str] = field(default_factory=list)
    suppressed: list[str] = field(default_factory=list)
    complete: bool = True

    def to_dict(self) -> dict:
        return {"command": self.command, "status": self.status,
                "passed": self.passed, "tools": self.tools,
                "diagnostics": self.diagnostics, "errors": self.errors,
                "warnings": self.warnings, "unverified": self.unverified,
                "suppressed": self.suppressed, "complete": self.complete}


def parse_clang_tidy(text: str) -> tuple[int, int, list[dict]]:
    errors = warnings = 0
    diags = []
    for line in (text or "").splitlines():
        m = _TIDY.match(line.strip())
        if not m:
            continue
        sev = m.group(3)
        if sev == "error":
            errors += 1
        elif sev == "warning":
            warnings += 1
        else:
            continue
        diags.append({"tool": "clang-tidy", "file": m.group(1),
                      "line": int(m.group(2)), "severity": sev,
                      "message": m.group(4)})
    return errors, warnings, diags


def parse_cppcheck(text: str) -> tuple[int, int, list[dict]]:
    errors = warnings = 0
    diags = []
    for line in (text or "").splitlines():
        m = _CPPCHECK.match(line.strip())
        if not m:
            continue
        sev = m.group(3)
        if sev == "error":
            errors += 1
        elif sev in ("warning", "performance", "portability"):
            warnings += 1
        else:
            continue
        diags.append({"tool": "cppcheck", "file": m.group(1),
                      "line": int(m.group(2)), "severity": sev,
                      "message": m.group(4)})
    return errors, warnings, diags


def _cross_includes() -> list[str]:
    """Extract the ARM newlib include dirs from the cross compiler."""
    import subprocess
    try:
        proc = subprocess.run(
            ["arm-none-eabi-gcc", "-mcpu=cortex-m3", "-mthumb", "-E", "-Wp,-v", "-xc", "/dev/null"],
            capture_output=True, text=True, timeout=30)
    except Exception:  # noqa: BLE001
        return []
    out = []
    for line in (proc.stderr or "").splitlines():
        line = line.strip()
        if line.startswith("/") and "arm-none-eabi" in line and Path(line).is_dir():
            out.append(line)
    return out


def _sources(project: Path) -> list[str]:
    out = []
    for pat in ("firmware/app/*.c", "firmware/bsp/*.c", "firmware/drivers/*.c"):
        out.extend(str(p) for p in sorted(project.glob(pat)))
    return out


def run_static_checks(project, profile: str = "target", toolchain=None,
                      runner=None, strict_warnings: bool = False) -> StaticCheckResult:
    if runner is None:
        from .build import run_command
        runner = run_command
    root = Path(project.root).resolve()
    build_dir = root / "firmware" / "build" / profile
    if not (build_dir / "compile_commands.json").exists():
        return StaticCheckResult(
            "fw check", "unverified", False,
            unverified=[f"未检查（缺少 {build_dir}/compile_commands.json，请先 fw build）"],
            complete=False)

    sources = _sources(root)
    tools: list[dict] = []
    diagnostics: list[dict] = []
    unverified: list[str] = []
    suppressed: list[str] = []
    errors = warnings = 0

    clang = shutil.which("clang-tidy")
    if clang:
        cmd = [clang, "-p", str(build_dir), "--quiet"]
        for inc in _cross_includes():
            cmd.append(f"--extra-arg=-I{inc}")
        cmd += sources
        rc, out, err = runner(cmd, root, timeout_s=300)
        e, w, d = parse_clang_tidy((out or "") + (err or ""))
        errors += e
        warnings += w
        diagnostics.extend(d)
        if rc != 0 and e == 0:
            errors += 1
            diagnostics.append({"tool": "clang-tidy", "file": "", "line": 0,
                                "severity": "error",
                                "message": f"clang-tidy 退出码 {rc}，未解析到诊断"})
        tools.append({"name": "clang-tidy", "found": True, "errors": e, "warnings": w})
    else:
        tools.append({"name": "clang-tidy", "found": False})
        unverified.append("未检查（缺少 clang-tidy）")

    cppcheck = shutil.which("cppcheck")
    if cppcheck:
        cmd = [cppcheck, f"--project={build_dir}/compile_commands.json",
               "--enable=warning,performance,portability", "--inline-suppr",
               "--error-exitcode=1", "-D__GNUC__=1",
               "--suppress=*:*/vendor/*",
               "--template={file}:{line}:{severity}:{message}"]
        suppressed.append("vendor/*：第三方 ST HAL/CMSIS 头在 cppcheck 下的已知误报，"
                          "不参与生成代码门禁（clang-tidy 仍检查生成代码）")
        rc, out, err = runner(cmd, root, timeout_s=300)
        # cppcheck --template writes diagnostics to stderr.
        e, w, d = parse_cppcheck((out or "") + (err or ""))
        errors += e
        warnings += w
        diagnostics.extend(d)
        if rc != 0 and e == 0:
            errors += 1
            diagnostics.append({"tool": "cppcheck", "file": "", "line": 0,
                                "severity": "error",
                                "message": f"cppcheck 退出码 {rc}，未解析到诊断"})
        tools.append({"name": "cppcheck", "found": True, "errors": e, "warnings": w})
    else:
        tools.append({"name": "cppcheck", "found": False})
        unverified.append("未检查（缺少 cppcheck）")

    if strict_warnings and warnings:
        errors += warnings
    passed = not errors and not unverified
    status = "pass" if passed else ("unverified" if unverified and not errors else "fail")
    return StaticCheckResult("fw check", status, passed, tools, diagnostics,
                             errors, warnings, unverified, suppressed,
                             complete=not unverified)


def write_report(project, result: StaticCheckResult) -> Path:
    return project.write_json("firmware/check.json", result.to_dict())
