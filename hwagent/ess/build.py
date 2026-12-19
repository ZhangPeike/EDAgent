"""Build adapter: CMake + arm-none-eabi-gcc, with honest degradation.

Missing tools never produce a fake pass: status becomes "unverified" with an
explicit 未构建 label and passed=False.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from ..errors import HwagentError

REQUIRED = ("arm-none-eabi-gcc", "cmake", "ninja", "arm-none-eabi-size")


@dataclass(frozen=True)
class ToolStatus:
    name: str
    found: bool
    path: str | None
    version: str | None

    def to_dict(self) -> dict:
        return {"name": self.name, "found": self.found,
                "path": self.path, "version": self.version}


@dataclass
class BuildResult:
    command: str
    profile: str
    status: str
    passed: bool
    toolchain: dict[str, dict]
    artifacts: dict = field(default_factory=dict)
    checks: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    unverified: list[str] = field(default_factory=list)
    complete: bool = True

    def to_dict(self) -> dict:
        return {"command": self.command, "profile": self.profile,
                "status": self.status, "passed": self.passed,
                "toolchain": self.toolchain, "artifacts": self.artifacts,
                "checks": self.checks, "errors": self.errors,
                "unverified": self.unverified, "complete": self.complete}


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def vendor_dir() -> Path:
    return repo_root() / "vendor"


def _version(path: str) -> str | None:
    try:
        out = subprocess.run([path, "--version"], capture_output=True, text=True,
                             timeout=20).stdout
    except Exception:  # noqa: BLE001
        return None
    line = (out or "").strip().splitlines()
    return line[0].strip() if line else None


def detect_toolchain(config=None) -> dict[str, ToolStatus]:
    overrides = {}
    if config is not None:
        ess = getattr(config, "ess", None) or {}
        if isinstance(ess, dict):
            overrides = {k: v for k, v in ess.items() if isinstance(v, str) and v}
    out: dict[str, ToolStatus] = {}
    for name in REQUIRED:
        path = overrides.get(name) or shutil.which(name)
        if path and not Path(path).exists():
            found = shutil.which(path)
            path = found or path
        out[name] = ToolStatus(name, bool(path and Path(path).exists()),
                               path, _version(path) if path else None)
    return out


def run_command(cmd: list[str], cwd: Path, timeout_s: int = 300) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True,
                              timeout=timeout_s)
    except subprocess.TimeoutExpired as e:
        # Kill the child but keep whatever it printed: a simulation that
        # finished its suite and then idled must still count as evidence.
        out = e.stdout or ""
        err = e.stderr or ""
        if isinstance(out, bytes):
            out = out.decode("utf-8", "replace")
        if isinstance(err, bytes):
            err = err.decode("utf-8", "replace")
        return 124, out, err
    return proc.returncode, proc.stdout, proc.stderr


def _parse_size(text: str) -> dict:
    m = re.search(r"^\s*(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\S+)\s+\S+", text, re.M)
    if not m:
        return {}
    text_n, data_n, bss_n = int(m.group(1)), int(m.group(2)), int(m.group(3))
    return {"text": text_n, "data": data_n, "bss": bss_n,
            "flash_bytes": text_n + data_n, "ram_bytes": data_n + bss_n}


def _limits(silicon: dict, profile: str) -> tuple[int, int]:
    flash = int(silicon.get("mcu", {}).get("flash_kb", 0)) * 1024
    ram = int(silicon.get("mcu", {}).get("ram_kb", 0)) * 1024
    if profile == "sim" and silicon.get("mcu", {}).get("family") == "stm32f1":
        return 128 * 1024, 8 * 1024
    return flash, ram


def _build_esp32(project, root: Path) -> BuildResult:
    """ESP-IDF build gate: `idf.py` is the judge; absent -> unverified."""
    idf = shutil.which("idf.py")
    tc = {"idf.py": {"name": "idf.py", "found": bool(idf), "path": idf,
                     "version": None}}
    if not idf:
        return BuildResult("fw build", "target", "unverified", False, tc,
                           unverified=["未构建（缺少 idf.py，ESP-IDF 工具链未安装）"],
                           complete=False)
    fw = root / "firmware"
    checks, errors = [], []
    for name, cmd in (("set-target", [idf, "set-target", "esp32"]),
                      ("build", [idf, "build"])):
        rc, out, err = run_command(cmd, fw, timeout_s=600)
        checks.append({"name": name, "status": "pass" if rc == 0 else "fail",
                       "details": [] if rc == 0 else [(err or out)[-400:]]})
        if rc != 0:
            errors.append(f"idf.py {name} 失败 ({rc})")
            break
    return BuildResult("fw build", "target", "pass" if not errors else "fail",
                       not errors, tc, artifacts={"build_dir": str(fw / "build")},
                       checks=checks, errors=errors, complete=not errors)


def _build_zephyr(project, root: Path, board: str = "qemu_riscv32") -> BuildResult:
    """Zephyr build/sim gate: `west` is the judge; absent -> unverified."""
    west = shutil.which("west")
    if not west:
        return BuildResult("fw build", "zephyr", "unverified", False,
                           {"west": {"name": "west", "found": False}},
                           unverified=["未构建（缺少 west/Zephyr 工具链）"], complete=False)
    zb = os.environ.setdefault("ZEPHYR_BASE", str(Path.home() / "zephyrproject/zephyr"))
    if not Path(zb).exists():
        return BuildResult("fw build", "zephyr", "unverified", False,
                           {"west": {"name": "west", "found": True, "path": west}},
                           unverified=[f"未构建（缺少 Zephyr 源码: {zb}）"], complete=False)
    os.environ.setdefault("ZEPHYR_SDK_INSTALL_DIR", str(Path.home() / "zephyr-sdk-0.17.0"))
    bdir = root / "firmware" / "zephyr" / "build"
    rc, out, err = run_command([west, "build", "-b", board, "-d", str(bdir),
                                str(root / "firmware/zephyr")], root, timeout_s=900)
    checks = [{"name": "west build", "status": "pass" if rc == 0 else "fail",
               "details": [] if rc == 0 else [(err or out)[-600:]]}]
    errors = [] if rc == 0 else [f"west build 失败 ({rc})"]
    if rc != 0:
        return BuildResult("fw build", "zephyr", "fail", False,
                           {"west": {"name": "west", "found": True, "path": west}},
                           artifacts={"build_dir": str(bdir)}, checks=checks,
                           errors=errors, complete=False)
    # qemu_riscv32 runner; firmware main loop runs forever -> timeout is expected.
    (bdir / "qemu.pid").unlink(missing_ok=True)
    rc2, out2, err2 = run_command([west, "build", "-d", str(bdir), "-t", "run"],
                                  root, timeout_s=25)
    text = (out2 or "") + (err2 or "")
    sim_ok = "HWAGENT BOOT" in text
    checks.append({"name": "qemu run", "status": "pass" if sim_ok else "unverified",
                   "details": [] if sim_ok else ["未观测到 HWAGENT BOOT 输出"]})
    return BuildResult("fw build", "zephyr", "pass", True,
                       {"west": {"name": "west", "found": True, "path": west}},
                       artifacts={"build_dir": str(bdir), "sim_boot": sim_ok},
                       checks=checks, errors=[] if sim_ok else [],
                       unverified=[] if sim_ok else ["仿真未观测到启动输出"],
                       complete=sim_ok)


def build(project, profile: str = "target", toolchain=None,
          runner=run_command, silicon: dict | None = None,
          config=None) -> BuildResult:
    root = Path(project.root).resolve()
    fw = root / "firmware"
    build_dir = fw / "build" / profile
    cmd = ["cmake", "-S", str(fw), "-B", str(build_dir), "-G", "Ninja",
           "-DCMAKE_TOOLCHAIN_FILE=cmake/arm-none-eabi.cmake",
           f"-DHWAGENT_PROFILE={profile}",
           f"-DHWAGENT_VENDOR_DIR={repo_root()}",
           "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON"]
    if profile == "sim":
        cmd.append("-DHWAGENT_SIM=ON")

    if silicon and (silicon.get("mcu") or {}).get("family") == "esp32":
        return _build_esp32(project, root)
    if (root / "px4").is_dir() and not (root / "firmware/CMakeLists.txt").exists():
        px4 = shutil.which("px4") or shutil.which("make")
        tc = {"px4": {"name": "px4", "found": bool(px4), "path": px4, "version": None}}
        return BuildResult("fw build", profile, "unverified", False, tc,
                           unverified=["未构建（PX4 板级配置已生成；缺少 PX4 工具链/参考仓库）"],
                           complete=False)

    tc = toolchain if toolchain is not None else detect_toolchain(config)
    tc_dict = {k: v.to_dict() for k, v in tc.items()}
    missing = [k for k, v in tc.items() if not v.found]
    if missing:
        return BuildResult(
            command="fw build", profile=profile, status="unverified",
            passed=False, toolchain=tc_dict,
            unverified=[f"未构建（缺少 {'/'.join(missing)}）"], complete=False)

    if profile == "sim" and silicon:
        q = (silicon.get("sim_profiles") or {}).get("qemu") or {}
        if q.get("available") is False:
            return BuildResult(
                command="fw build", profile=profile, status="unverified",
                passed=False, toolchain=tc_dict,
                unverified=[f"未构建（{q.get('reason') or '目标无仿真 profile'}）"],
                complete=False)

    checks: list[dict] = []
    errors: list[str] = []
    rc, out, err = runner(cmd, root)
    checks.append({"name": "configure", "status": "pass" if rc == 0 else "fail",
                   "details": [] if rc == 0 else [err[-400:]]})
    if rc != 0:
        errors.append(f"cmake configure 失败 ({rc})")
        return BuildResult("fw build", profile, "fail", False, tc_dict,
                           checks=checks, errors=errors, complete=False)

    rc, out, err = runner(["cmake", "--build", str(build_dir)], root)
    detail = (err or out or "")[-600:]
    checks.append({"name": "compile", "status": "pass" if rc == 0 else "fail",
                   "details": [] if rc == 0 else [detail]})
    if rc != 0:
        errors.append(f"编译失败 ({rc})")
        return BuildResult("fw build", profile, "fail", False, tc_dict,
                           checks=checks, errors=errors, complete=False)

    elf = build_dir / "firmware.elf"
    rc, out, err = runner(["arm-none-eabi-size", str(elf)], root)
    size = _parse_size(out or "")
    if rc != 0 or not size:
        errors.append(f"arm-none-eabi-size 无法解析 ({rc}): {(err or out)[-200:]}")
    artifacts = {"elf": str(elf), "map": str(build_dir / "firmware.map"),
                 "size": size}
    if silicon:
        flash, ram = _limits(silicon, profile)
        if size:
            size["flash_pct"] = round(size["flash_bytes"] / flash * 100.0, 2) if flash else None
            size["ram_pct"] = round(size["ram_bytes"] / ram * 100.0, 2) if ram else None
            if flash and size["flash_bytes"] > flash:
                errors.append(f"Flash 超限: {size['flash_bytes']} > {flash}")
            if ram and size["ram_bytes"] > ram:
                errors.append(f"RAM 超限: {size['ram_bytes']} > {ram}")
    passed = not errors
    return BuildResult("fw build", profile, "pass" if passed else "fail",
                       passed, tc_dict, artifacts=artifacts, checks=checks,
                       errors=errors, complete=passed)


def write_report(project, result: BuildResult, key: str = "build") -> Path:
    return project.write_json(f"firmware/{key}.json", result.to_dict())
