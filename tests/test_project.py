# tests/test_project.py
import json
from pathlib import Path

import pytest
import yaml

from hwagent.config import Config, load_config
from hwagent.errors import UsageError
from hwagent.fsutil import atomic_write_text, tree_hashes
from hwagent.project import Project


def test_create_and_load_project(tmp_path):
    p = Project.create(tmp_path / "p1", "blink1", "555 呼吸灯")
    assert (p.root / "project.json").exists()
    assert (p.root / "checkpoints").is_dir()
    assert Project.load(p.root).name == "blink1"
    p.write_doc("board", {"kind": "board-model", "board": {"name": "blink1"}})
    assert p.read_doc("board")["board"]["name"] == "blink1"


def test_create_refuses_nonempty_dir(tmp_path):
    root = tmp_path / "p1"
    root.mkdir()
    (root / "x").write_text("x")
    with pytest.raises(UsageError):
        Project.create(root, "x", "p")


def test_status_reports_missing_sections(tmp_path):
    p = Project.create(tmp_path / "p1", "x", "p")
    s = p.status()
    assert s["has_requirements"] is False
    assert s["has_board"] is False
    assert s["locked_constraints"] == 0


def test_atomic_write_replaces(tmp_path):
    f = tmp_path / "a.txt"
    atomic_write_text(f, "one")
    atomic_write_text(f, "two")
    assert f.read_text() == "two"
    assert not list(tmp_path.glob(".a.txt.*"))


def test_tree_hashes_excludes(tmp_path):
    (tmp_path / "a").write_text("a")
    (tmp_path / "skip").mkdir()
    (tmp_path / "skip" / "b").write_text("b")
    h = tree_hashes(tmp_path, exclude=("skip",))
    assert "a" in h and "skip/b" not in h


def test_config_env_override(monkeypatch, tmp_path):
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text(yaml.safe_dump({"llm": {"base_url": "http://x", "model": "m1"}}))
    monkeypatch.setenv("HWAGENT_LLM_API_KEY", "k")
    cfg = load_config(cfg_file)
    assert isinstance(cfg, Config)
    assert cfg.llm_enabled is True
    assert cfg.model == "m1"
