"""Gated live acceptance: real ARM build + static check (case ④)."""
from __future__ import annotations

import json
import shutil

import pytest

from hwagent.cli import main
from hwagent.project import Project
from test_ess_case45_offline import MCU_SIGNALS, _make_project

pytestmark = pytest.mark.skipif(
    not (shutil.which("arm-none-eabi-gcc") and shutil.which("cmake")
         and shutil.which("ninja") and shutil.which("clang-tidy")
         and shutil.which("cppcheck")),
    reason="ARM 工具链/静态检查器缺失")


def test_case4_real_build_and_static(tmp_path, capsys):
    p = _make_project(tmp_path)
    assert main(["fw", "init", str(p.root), "--mcu", "STM32F103C8T6", "--json"]) == 0
    capsys.readouterr()
    assert main(["fw", "build", str(p.root), "--json"]) == 0
    capsys.readouterr()
    build = json.loads((p.root / "firmware/build.json").read_text())
    assert build["status"] == "pass"
    assert build["artifacts"]["elf"].endswith("firmware.elf")
    assert build["artifacts"]["size"]["flash_pct"] < 100
    assert build["artifacts"]["size"]["ram_pct"] < 100
    assert main(["fw", "check", str(p.root), "--json"]) == 0
    capsys.readouterr()
    static = json.loads((p.root / "firmware/check.json").read_text())
    assert static["errors"] == 0
