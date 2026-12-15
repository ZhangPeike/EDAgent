"""Task 7: build adapter contracts (fake runner; no compiler needed)."""
from __future__ import annotations

from pathlib import Path

from hwagent.ess.build import ToolStatus, build, detect_toolchain, run_command


class FakeProject:
    def __init__(self, root: Path):
        self.root = root


def _tc(found=True):
    return {n: ToolStatus(n, found, f"/usr/bin/{n}" if found else None,
                          "1.0" if found else None)
            for n in ("arm-none-eabi-gcc", "cmake", "ninja", "arm-none-eabi-size")}


def test_missing_toolchain_is_unverified(tmp_path):
    tc = {n: ToolStatus(n, n == "cmake", "/usr/bin/cmake" if n == "cmake" else None,
                        "1.0" if n == "cmake" else None)
          for n in ("arm-none-eabi-gcc", "cmake", "ninja", "arm-none-eabi-size")}

    def boom(*a, **k):
        raise AssertionError("must not run commands when tools are missing")

    r = build(FakeProject(tmp_path), "target", toolchain=tc, runner=boom)
    assert r.status == "unverified" and not r.passed
    assert any("未构建" in u for u in r.unverified)


def test_successful_fake_build(tmp_path):
    calls = []

    def runner(cmd, cwd, timeout_s=300):
        calls.append(cmd)
        if cmd[0] == "cmake" and "--build" not in cmd:
            return 0, "", ""
        if cmd[0] == "cmake":
            return 0, "", ""
        if cmd[0] == "arm-none-eabi-size":
            text = "   text    data     bss     dec     hex filename\n"
            text += "    100       0       0     100      64 firmware.elf\n"
            return 0, text, ""
        return 0, "", ""

    r = build(FakeProject(tmp_path), "target", toolchain=_tc(), runner=runner,
              silicon={"mcu": {"flash_kb": 64, "ram_kb": 20, "family": "stm32f1"}})
    assert r.passed and r.status == "pass"
    assert r.artifacts["size"]["text"] == 100
    assert r.artifacts["size"]["flash_pct"] == round(100 / (64 * 1024) * 100, 2)
    assert any("--build" in c for c in calls)


def test_compile_error_fails(tmp_path):
    def runner(cmd, cwd, timeout_s=300):
        if cmd[0] == "cmake" and "--build" in cmd:
            return 1, "", "error: something bad"
        return 0, "", ""

    r = build(FakeProject(tmp_path), "target", toolchain=_tc(), runner=runner)
    assert r.status == "fail" and not r.passed
    assert "编译失败" in r.errors[0]


def test_flash_overrun_fails(tmp_path):
    def runner(cmd, cwd, timeout_s=300):
        if cmd[0] == "arm-none-eabi-size":
            text = "   text    data     bss     dec     hex filename\n"
            text += "  70000       0       0   70000      64 firmware.elf\n"
            return 0, text, ""
        return 0, "", ""

    r = build(FakeProject(tmp_path), "target", toolchain=_tc(), runner=runner,
              silicon={"mcu": {"flash_kb": 64, "ram_kb": 20, "family": "stm32f1"}})
    assert not r.passed and any("Flash" in e for e in r.errors)


def test_size_failure_fails(tmp_path):
    def runner(cmd, cwd, timeout_s=300):
        if cmd[0] == "arm-none-eabi-size":
            return 1, "", "no such file"
        return 0, "", ""

    r = build(FakeProject(tmp_path), "target", toolchain=_tc(), runner=runner)
    assert not r.passed and any("size" in e for e in r.errors)


def test_detect_toolchain_reports_missing():
    tc = detect_toolchain()
    assert set(tc) == {"arm-none-eabi-gcc", "cmake", "ninja", "arm-none-eabi-size"}
    assert all(isinstance(v.found, bool) for v in tc.values())


def test_run_command(tmp_path):
    rc, out, err = run_command(["/bin/echo", "hi"], tmp_path, timeout_s=10)
    assert rc == 0 and "hi" in out
