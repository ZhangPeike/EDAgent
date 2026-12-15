"""Gated live acceptance: QEMU simulation (F103) + G431 unavailable contract."""
from __future__ import annotations

import json
import shutil

import pytest

from hwagent.cli import main
from test_ess_case45_offline import _make_project

pytestmark = pytest.mark.skipif(
    not (shutil.which("qemu-system-arm") and shutil.which("arm-none-eabi-gcc")
         and shutil.which("cmake") and shutil.which("ninja")),
    reason="qemu-system-arm / ARM 工具链未安装")


def test_f103_sim_profile_and_run(tmp_path, capsys):
    p = _make_project(tmp_path)
    assert main(["fw", "init", str(p.root), "--mcu", "STM32F103C8T6", "--json"]) == 0
    capsys.readouterr()
    assert main(["fw", "build", str(p.root), "--profile", "sim", "--json"]) == 0
    capsys.readouterr()
    rc = main(["fw", "test", str(p.root), "--target", "sim", "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert payload["machine"]["machine"] == "stm32vldiscovery"
    assert payload["machine"]["ram_kb"] == 8
    assert payload["machine"]["dma"] == "disabled"
    assert payload["complete"] is False
    assert rc == 0


def test_g431_sim_is_unverified(tmp_path, capsys):
    p = _make_project(tmp_path)
    assert main(["fw", "init", str(p.root), "--mcu", "STM32F103C8T6", "--json"]) == 0
    capsys.readouterr()
    assert main(["fw", "migrate", str(p.root), "--to", "STM32G431CB", "--json"]) == 0
    capsys.readouterr()
    rc = main(["fw", "test", str(p.root), "--target", "sim", "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert rc == 1
    assert payload["status"] == "unverified"
    assert payload["passed"] is False
