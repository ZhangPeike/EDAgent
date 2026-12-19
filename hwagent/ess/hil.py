"""HIL / simulation backends (design §6.4).

QEMU is the simulation backend; the host build runs the same test suite.
Missing simulators/machines are reported as `unverified`, never as a pass.
"""
from __future__ import annotations

import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from ..errors import HwagentError

_TEST_RE = re.compile(r"HWAGENT_TEST:([^:\s]+):(PASS|FAIL|SKIP)")
_METRIC_RE = re.compile(r"HWAGENT_METRIC:([A-Za-z0-9_.-]+)=([^\s]+)")
_DONE_RE = re.compile(r"HWAGENT_SIM_DONE")


@dataclass
class TestRunResult:
    backend: str
    status: str
    passed: bool
    machine: dict | None = None
    tests: list[dict] = field(default_factory=list)
    summary: dict = field(default_factory=dict)
    metrics: dict = field(default_factory=dict)
    unverified: list[str] = field(default_factory=list)
    output_tail: str = ""
    complete: bool = True

    def to_dict(self) -> dict:
        return {"backend": self.backend, "status": self.status,
                "passed": self.passed, "machine": self.machine,
                "tests": self.tests, "summary": self.summary,
                "metrics": self.metrics,
                "unverified": self.unverified,
                "output_tail": self.output_tail, "complete": self.complete}


def simulation_profile(silicon: dict) -> dict:
    prof = (silicon.get("sim_profiles") or {}).get("qemu") or {}
    if not prof.get("available", True):
        return {"available": False, "reason": prof.get("reason") or "无可用仿真机器模型"}
    return {"available": True, "machine": prof.get("machine"),
            "cpu": prof.get("cpu"), "ram_kb": prof.get("ram_kb"),
            "flash_kb": prof.get("flash_kb"), "dma": prof.get("dma"),
            "console": prof.get("console"),
            "limitations": prof.get("limitations") or []}


def _parse_tests(text: str) -> tuple[list[dict], bool]:
    tests = [{"id": m.group(1), "status": m.group(2).lower()}
             for m in _TEST_RE.finditer(text or "")]
    return tests, bool(_DONE_RE.search(text or ""))


def _parse_metrics(text: str) -> dict:
    out: dict = {}
    for m in _METRIC_RE.finditer(text or ""):
        value = m.group(2)
        try:
            out[m.group(1)] = float(value) if "." in value else int(value)
        except ValueError:
            out[m.group(1)] = value
    return out


class QemuBackend:
    name = "qemu"

    def available(self) -> bool:
        return shutil.which("qemu-system-arm") is not None

    def run(self, project, profile: str = "sim", suite: Path | None = None,
            timeout_s: int = 30, runner=None) -> TestRunResult:
        if runner is None:
            from .build import run_command
            runner = run_command
        if not self.available():
            return TestRunResult(
                self.name, "unverified", False,
                unverified=["未仿真（缺少 qemu-system-arm）"], complete=False)
        silicon = _silicon(project)
        prof = simulation_profile(silicon)
        if not prof.get("available"):
            return TestRunResult(
                self.name, "unverified", False, machine=prof,
                unverified=[prof.get("reason") or "仿真不可用"], complete=False)
        elf = Path(project.root).resolve() / "firmware" / "build" / "sim" / "firmware.elf"
        if not elf.exists():
            return TestRunResult(
                self.name, "unverified", False, machine=prof,
                unverified=[f"未仿真（缺少 {elf}，请先 fw build --profile sim）"],
                complete=False)
        cmd = ["qemu-system-arm", "-M", str(prof["machine"]), "-cpu", str(prof["cpu"]),
               "-display", "none", "-serial", "none",
               "-semihosting-config", "enable=on,target=native",
               "-kernel", str(elf)]
        try:
            rc, out, err = runner(cmd, Path(project.root).resolve(), timeout_s=timeout_s)
        except Exception as e:  # noqa: BLE001 - timeout or exec failure
            return TestRunResult(self.name, "fail", False, machine=prof,
                                 unverified=list(prof.get("limitations") or []),
                                 output_tail=str(e)[-400:], complete=False)
        # QEMU writes the semihosting console to stderr, so parse both streams.
        text = (out or "") + (err or "")
        tests, done = _parse_tests(text)
        failed = [t for t in tests if t["status"] == "fail"]
        # The suite has 5 cases; a timeout after only some of them is not a
        # pass, even if HWAGENT_SIM_DONE leaked from a previous run.
        passed = done and not failed and len(tests) >= 6
        unverified = list(prof.get("limitations") or [])
        if not done:
            unverified.append("仿真未输出 HWAGENT_SIM_DONE（可能卡死）")
        return TestRunResult(
            self.name, "pass" if passed else "fail", passed, machine=prof,
            tests=tests,
            summary={"passed": sum(1 for t in tests if t["status"] == "pass"),
                     "failed": len(failed),
                     "skipped": sum(1 for t in tests if t["status"] == "skip")},
            metrics=_parse_metrics(text),
            unverified=unverified, output_tail=text[-400:],
            complete=False)  # sim != real board; never claim completeness


class HostBackend:
    name = "host"

    def available(self) -> bool:
        return shutil.which("gcc") is not None

    def run(self, project, profile: str = "host", suite: Path | None = None,
            timeout_s: int = 60, runner=None) -> TestRunResult:
        if runner is None:
            from .build import run_command
            runner = run_command
        if not self.available():
            return TestRunResult(self.name, "unverified", False,
                                 unverified=["未测试（缺少 gcc）"], complete=False)
        fw = Path(project.root).resolve() / "firmware"
        build_dir = fw / "build" / "host"
        cfg = runner(["cmake", "-S", str(fw), "-B", str(build_dir), "-G", "Ninja",
                      "-DCMAKE_TOOLCHAIN_FILE=cmake/host-gcc.cmake",
                      f"-DHWAGENT_VENDOR_DIR={_repo_root()}"],
                     Path(project.root).resolve(), timeout_s=120)
        if cfg[0] != 0:
            return TestRunResult(self.name, "fail", False,
                                 output_tail=cfg[2][-400:], complete=False)
        bld = runner(["cmake", "--build", str(build_dir), "--target", "fw_tests_host"],
                     Path(project.root).resolve(), timeout_s=180)
        if bld[0] != 0:
            return TestRunResult(self.name, "fail", False,
                                 output_tail=bld[2][-400:], complete=False)
        exe = build_dir / "fw_tests_host"
        if not exe.exists():
            exe = build_dir / "fw_tests_host.elf"
        if not exe.exists():
            return TestRunResult(self.name, "fail", False,
                                 output_tail="缺少 fw_tests_host 可执行文件",
                                 complete=False)
        rc, out, err = runner([str(exe)], Path(project.root).resolve(), timeout_s=timeout_s)
        tests, done = _parse_tests(out or "")
        failed = [t for t in tests if t["status"] == "fail"]
        passed = rc == 0 and not failed and len(tests) >= 6
        return TestRunResult(
            self.name, "pass" if passed else "fail", passed, tests=tests,
            summary={"passed": sum(1 for t in tests if t["status"] == "pass"),
                     "failed": len(failed),
                     "skipped": sum(1 for t in tests if t["status"] == "skip")},
            metrics=_parse_metrics(out or ""),
            output_tail=(out or "")[-400:], complete=passed)


def probe_backends() -> dict:
    """Detect simulation/HIL tooling honestly (never assumes availability)."""
    out: dict = {}
    for key, exe in (("renode", "renode"),
                     ("qemu-system-arm", "qemu-system-arm"),
                     ("qemu-system-xtensa", "qemu-system-xtensa"),
                     ("qemu-system-riscv32", "qemu-system-riscv32"),
                     ("openocd", "openocd"),
                     ("pyocd", "pyocd"),
                     ("st-flash", "st-flash")):
        path = shutil.which(exe)
        out[key] = {"found": bool(path), "path": path}
    return out


class OpenOCDBackend:
    name = "openocd"

    def available(self) -> bool:
        return any(shutil.which(x) for x in ("openocd", "pyocd"))

    def run(self, project, profile: str = "target", suite: Path | None = None,
            timeout_s: int = 30, runner=None) -> TestRunResult:
        probes = probe_backends()
        found = [k for k in ("openocd", "pyocd", "st-flash") if probes[k]["found"]]
        if not found:
            reason = "实板 HIL 未执行（缺少 openocd/pyocd/st-flash 调试器）"
        else:
            reason = "实板 HIL 未执行（已发现调试器，但未连接实板/串口）"
        return TestRunResult(
            self.name, "unverified", False, unverified=[reason], complete=False)


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _silicon(project) -> dict:
    import yaml
    p = Path(project.root) / "silicon.yaml"
    if not p.exists():
        raise HwagentError(f"缺少 {p}，请先 fw init")
    return yaml.safe_load(p.read_text(encoding="utf-8"))


def run_fw_tests(project, target: str = "sim", suite: Path | None = None,
                 runner=None) -> dict:
    if target == "sim":
        backend = QemuBackend()
    elif target == "host":
        backend = HostBackend()
    else:
        backend = OpenOCDBackend()
    result = backend.run(project, suite=suite, runner=runner)
    payload = result.to_dict()
    payload["command"] = "fw test"
    payload["target"] = target
    payload["backends"] = probe_backends()
    return payload
