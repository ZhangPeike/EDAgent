"""Gated live acceptance: real ESP-IDF build for the ESP32 target."""
from __future__ import annotations

import json
import os
import shutil

import pytest

from hwagent.cli import main
from test_ess_esp32 import _make_esp_project

pytestmark = pytest.mark.skipif(
    shutil.which("idf.py") is None or os.environ.get("HWAGENT_ESP") == "0",
    reason="ESP-IDF (idf.py) 未安装或被 HWAGENT_ESP=0 禁用")


def test_esp32_real_idf_build(tmp_path, capsys):
    p = _make_esp_project(tmp_path)
    assert main(["fw", "init", str(p.root), "--mcu", "ESP32", "--json"]) == 0
    capsys.readouterr()
    rc = main(["fw", "build", str(p.root), "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert rc == 0, payload
    assert payload["status"] == "pass" and payload["passed"] is True
    assert all(c["status"] == "pass" for c in payload["checks"])
