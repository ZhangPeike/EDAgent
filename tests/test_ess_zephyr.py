"""E3: Zephyr/RISC-V cross-architecture migration."""
from __future__ import annotations

import json

from hwagent.cli import main
from test_ess_case45_offline import _make_project


def test_cross_arch_migration_generates_zephyr(tmp_path, capsys):
    p = _make_project(tmp_path)
    assert main(["fw", "init", str(p.root), "--mcu", "STM32F103C8T6", "--json"]) == 0
    capsys.readouterr()
    rc = main(["fw", "migrate", str(p.root), "--to", "ESP32C3",
               "--target", "zephyr", "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert rc == 0, payload
    assert payload["status"] == "applied_unverified"
    assert payload["complete"] is False
    cats = {d["category"] for d in payload["diff"]}
    assert "arch" in cats
    assert any("west" in u or "构建" in u for u in payload["unverified"])
    z = p.root / "firmware/zephyr"
    assert (z / "CMakeLists.txt").exists()
    assert (z / "prj.conf").exists()
    main_c = (z / "src/main.c").read_text()
    assert "K_THREAD_DEFINE(comm_tid" in main_c
    assert "HWAGENT BOOT" in main_c
    assert any((z / "boards").glob("*.overlay"))
    silicon = (p.root / "silicon.yaml").read_text()
    assert "family: riscv32" in silicon and "core: rv32imc" in silicon
    assert "adapter: zephyr" in silicon
