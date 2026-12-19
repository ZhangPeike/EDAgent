"""E2: industry sample templates (demo-level skeletons)."""
from __future__ import annotations

import json

from hwagent.cli import main


def test_drone_fc_template(tmp_path, capsys):
    rc = main(["app", "new", "drone-fc", "-o", str(tmp_path / "drone"), "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert rc == 0
    assert payload["template"] == "drone-fc" and payload["level"] == "demo"
    assert (tmp_path / "drone/px4/default.px4board").exists()
    assert "attitude_control" in (tmp_path / "drone/manifest.json").read_text()
    assert not any(p.suffix == ".c" for p in (tmp_path / "drone").rglob("*"))


def test_ugv_av_template(tmp_path, capsys):
    rc = main(["app", "new", "ugv-av", "-o", str(tmp_path / "ugv"), "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert rc == 0
    pkg = tmp_path / "ugv/ros2_ws/src/hwagent_ugv"
    assert (pkg / "package.xml").exists()
    assert (pkg / "hwagent_ugv/sensor_node.py").exists()
    assert (pkg / "hwagent_ugv/chassis_node.py").exists()
    assert (pkg / "config/nav2_params.yaml").exists()
    assert "perception" in (tmp_path / "ugv/manifest.json").read_text()


def test_app_rejects_nonempty_out(tmp_path):
    (tmp_path / "x").mkdir()
    (tmp_path / "x/a.txt").write_text("x")
    rc = main(["app", "new", "drone-fc", "-o", str(tmp_path / "x"), "--json"])
    assert rc == 2
