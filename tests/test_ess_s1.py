"""E3/S1: PX4 FMUv6X reference project + ADIS16470 revision + PX4 config/diff."""
from __future__ import annotations

import json

from hwagent.cli import main


def test_s1_new_reference_project(tmp_path, capsys):
    capsys.readouterr()
    rc = main(["s1", "new", "-o", str(tmp_path / "s1"), "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert rc == 0, payload
    assert len(payload["sensors"]) == 3
    assert (tmp_path / "s1/board.yaml").exists()
    assert any(s["type"] == "ICM42649" for s in payload["sensors"])


def test_s1_revise_adis16470_exposes_mechanical_conflict(tmp_path, capsys):
    main(["s1", "new", "-o", str(tmp_path / "s1"), "--json"])
    capsys.readouterr()
    rc = main(["s1", "revise", str(tmp_path / "s1"), "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert rc == 0
    assert payload["changes"][0]["new_mpn"] == "ADIS16470"
    assert any(f["rule"] == "S1-MECH-001" for f in payload["findings"])
    assert any("mount_on_imu_daughter_board_via_fpc"
               in f.get("alternatives", []) for f in payload["findings"])
    assert any("机械" in a["text"] or "外壳" in a["text"] for a in payload["assumptions"])


def test_px4_init_generates_config_and_zero_diff(tmp_path, capsys):
    main(["s1", "new", "-o", str(tmp_path / "s1"), "--json"])
    main(["s1", "revise", str(tmp_path / "s1"), "--json"])
    capsys.readouterr()
    rc = main(["fw", "init", str(tmp_path / "s1"), "--mcu", "STM32H753",
               "--target", "px4", "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert rc == 0, payload
    assert payload["target"] == "px4"
    assert payload["px4_diff"] == []
    assert payload["pins"] > 20
    assert "PX4 构建验证" in " ".join(payload["unverified"])
    assert (tmp_path / "s1/px4/default.px4board").exists()
    assert (tmp_path / "s1/px4/board_config.h").exists()
    assert (tmp_path / "s1/px4/rc.board_sensors").exists()
    silicon = (tmp_path / "s1/silicon.yaml").read_text()
    assert "family: stm32h7" in silicon and "PH0" in silicon and "SPI1_SCK" in silicon
    assert "HSE 16MHz" in silicon
    rc2 = main(["fw", "build", str(tmp_path / "s1"), "--json"])
    b = json.loads(capsys.readouterr().out)
    assert rc2 == 1 and b["status"] == "unverified"


def test_px4_init_without_revision_fails_diff(tmp_path, capsys):
    main(["s1", "new", "-o", str(tmp_path / "s1"), "--json"])
    capsys.readouterr()
    rc = main(["fw", "init", str(tmp_path / "s1"), "--mcu", "STM32H753",
               "--target", "px4", "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert rc == 1 and payload["status"] == "fail"
    assert any("结构化 diff" in e for e in payload["errors"])
