"""Gated live EDA acceptance for case ④ (LQFP48 board).

Skipped unless lceda-pro is present, HWAGENT_EDA != 0, and the STM32 MCU
catalog rows have been resolved live. Never fabricates an editor verdict.
"""
from __future__ import annotations

import json
import os
import shutil

import pytest

from hwagent.cli import main
from hwagent.parts.catalog import Catalog

pytestmark = pytest.mark.skipif(
    shutil.which("lceda-pro") is None or os.environ.get("HWAGENT_EDA") == "0",
    reason="嘉立创EDA CLI 未安装或被 HWAGENT_EDA=0 禁用")


@pytest.fixture(scope="module")
def catalog_has_mcu():
    cat = Catalog.load("hardware-knowledge/parts/catalog.json")
    if "stm32f103c8t6_lqfp48" not in cat.entries:
        pytest.skip("STM32 MCU 料号尚未 live 解析入库")


def test_case4_new_live_eda(tmp_path, capsys, catalog_has_mcu, monkeypatch):
    monkeypatch.setenv("HWAGENT_CONFIG", str(tmp_path / "no-config.yaml"))
    rc = main(["new", "STM32F103C8T6 最小系统板：LED、按键、UART 日志",
               "-o", str(tmp_path / "mcu1"), "--no-llm", "--json"])
    out = capsys.readouterr().out
    payload = json.loads(out)
    # The editor verdicts are authoritative; a live failure must stay visible.
    verify = payload.get("verify") or {}
    statuses = {c["name"]: c["status"] for c in verify.get("checks", [])}
    if "eda_erc" in statuses:
        assert statuses["eda_erc"] in ("pass", "fail", "unverified")
    eda = payload.get("eda") or {}
    if eda.get("failure"):
        pytest.fail(f"live EDA 构建失败（如实记录）: {eda['failure']}")
    assert rc in (0, 1)
