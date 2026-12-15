"""Task 8: clang-tidy/cppcheck parsing and the 0-error gate."""
from __future__ import annotations

from pathlib import Path

from hwagent.ess.static_check import (parse_clang_tidy, parse_cppcheck,
                                      run_static_checks)


class FakeProject:
    def __init__(self, root: Path):
        self.root = root


def test_clang_tidy_parses_warning_and_error():
    text = ("/p/app.c:10:5: warning: unused variable 'x' [clang-diagnostic-unused]\n"
            "/p/app.c:20:1: error: something bad [bugprone-x]\n")
    errors, warnings, diags = parse_clang_tidy(text)
    assert (errors, warnings) == (1, 1)
    assert diags[0]["severity"] == "warning"


def test_clang_tidy_ignores_notes():
    text = "/p/app.c:1:1: note: something\n/p/app.c:2:1: error: bad\n"
    errors, warnings, diags = parse_clang_tidy(text)
    assert (errors, warnings) == (1, 0)
    assert len(diags) == 1


def test_cppcheck_parses_severity():
    text = ("/p/main.c:5:error: nullPointer [nullPointer]\n"
            "/p/main.c:9:warning: uninitvar [uninitvar]\n")
    errors, warnings, diags = parse_cppcheck(text)
    assert (errors, warnings) == (1, 1)


def test_missing_build_dir_is_unverified(tmp_path):
    r = run_static_checks(FakeProject(tmp_path), "target")
    assert r.status == "unverified" and not r.passed
    assert any("未检查" in u for u in r.unverified)


def test_zero_errors_pass_with_warnings(tmp_path):
    (tmp_path / "firmware/build/target").mkdir(parents=True)
    (tmp_path / "firmware/build/target/compile_commands.json").write_text("[]")
    for d in ("firmware/app", "firmware/bsp", "firmware/drivers"):
        (tmp_path / d).mkdir(parents=True)

    def runner(cmd, cwd, timeout_s=300):
        if "clang-tidy" in cmd[0]:
            return 0, "/p/app.c:1:1: warning: w [w]\n", ""
        if "cppcheck" in cmd[0]:
            return 0, "", "/p/app.c:2:warning: w2 [w2]\n"
        return 0, "", ""

    r = run_static_checks(FakeProject(tmp_path), "target", runner=runner)
    assert r.errors == 0 and r.passed
    assert r.warnings == 2


def test_one_error_fails(tmp_path):
    (tmp_path / "firmware/build/target").mkdir(parents=True)
    (tmp_path / "firmware/build/target/compile_commands.json").write_text("[]")
    for d in ("firmware/app", "firmware/bsp", "firmware/drivers"):
        (tmp_path / d).mkdir(parents=True)

    def runner(cmd, cwd, timeout_s=300):
        if "clang-tidy" in cmd[0]:
            return 0, "/p/app.c:1:1: error: bad [b]\n", ""
        if "cppcheck" in cmd[0]:
            return 0, "", ""
        return 0, "", ""

    r = run_static_checks(FakeProject(tmp_path), "target", runner=runner)
    assert r.errors == 1 and not r.passed and r.status == "fail"


def test_vendor_suppression_is_recorded(tmp_path):
    (tmp_path / "firmware/build/target").mkdir(parents=True)
    (tmp_path / "firmware/build/target/compile_commands.json").write_text("[]")
    for d in ("firmware/app", "firmware/bsp", "firmware/drivers"):
        (tmp_path / d).mkdir(parents=True)

    def runner(cmd, cwd, timeout_s=300):
        if "clang-tidy" in cmd[0]:
            return 0, "", ""
        if "cppcheck" in cmd[0]:
            assert "--suppress=*:*/vendor/*" in cmd
            return 0, "", ""
        return 0, "", ""

    r = run_static_checks(FakeProject(tmp_path), "target", runner=runner)
    assert r.passed and r.suppressed and "vendor" in r.suppressed[0]


def test_tool_exit_code_without_diagnostics_fails(tmp_path):
    (tmp_path / "firmware/build/target").mkdir(parents=True)
    (tmp_path / "firmware/build/target/compile_commands.json").write_text("[]")
    for d in ("firmware/app", "firmware/bsp", "firmware/drivers"):
        (tmp_path / d).mkdir(parents=True)

    def runner(cmd, cwd, timeout_s=300):
        if "clang-tidy" in cmd[0]:
            return 2, "", ""          # crashed, no diagnostics
        if "cppcheck" in cmd[0]:
            return 0, "", ""
        return 0, "", ""

    r = run_static_checks(FakeProject(tmp_path), "target", runner=runner)
    assert r.errors == 1 and not r.passed


def test_strict_warnings_fail(tmp_path):
    (tmp_path / "firmware/build/target").mkdir(parents=True)
    (tmp_path / "firmware/build/target/compile_commands.json").write_text("[]")
    for d in ("firmware/app", "firmware/bsp", "firmware/drivers"):
        (tmp_path / d).mkdir(parents=True)

    def runner(cmd, cwd, timeout_s=300):
        if "clang-tidy" in cmd[0]:
            return 0, "/p/app.c:1:1: warning: w [w]\n", ""
        if "cppcheck" in cmd[0]:
            return 0, "", ""
        return 0, "", ""

    r = run_static_checks(FakeProject(tmp_path), "target", runner=runner,
                          strict_warnings=True)
    assert not r.passed and r.errors == 1
