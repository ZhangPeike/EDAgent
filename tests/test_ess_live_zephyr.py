"""Gated live acceptance: real Zephyr/RISC-V build (+ QEMU boot)."""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest

from hwagent.cli import main
from test_ess_case45_offline import _make_project

_ZEPHYR_BASE = Path(os.environ.get("ZEPHYR_BASE",
                                   str(Path.home() / "zephyrproject/zephyr")))
pytestmark = pytest.mark.skipif(
    shutil.which("west") is None or not _ZEPHYR_BASE.exists()
    or os.environ.get("HWAGENT_ZEPHYR") == "0",
    reason="west/Zephyr SDK 未安装或被 HWAGENT_ZEPHYR=0 禁用")


def test_cross_arch_zephyr_real_build(tmp_path, capsys):
    p = _make_project(tmp_path)
    assert main(["fw", "init", str(p.root), "--mcu", "STM32F103C8T6", "--json"]) == 0
    capsys.readouterr()
    rc = main(["fw", "migrate", str(p.root), "--to", "ESP32C3",
               "--target", "zephyr", "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert rc == 0, payload
    assert payload["checks"][1]["status"] == "pass", payload
    assert payload["checks"][3]["status"] in ("pass", "unverified")
