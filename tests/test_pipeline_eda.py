"""Pipeline `new` integration: live EDA build, cache refresh, offline degradation."""
import json
from pathlib import Path

from hwagent import cli
from hwagent.config import Config
from hwagent.pipeline import create

ROOT = Path(__file__).resolve().parents[1]
CFG = Config(parts_catalog=str(ROOT / "hardware-knowledge/parts/catalog.json"),
             rules_dir=str(ROOT / "hardware-knowledge/interfaces"))


class UnavailableAdapter:
    available = False


class BrokenAdapter:
    """Editor reported present, but the very first scaffold call fails."""

    available = True

    def __init__(self):
        self.closed: list[str] = []

    def open_bare(self):
        from hwagent.eda.base import EdaError
        raise EdaError("模拟：编辑器启动失败")

    def close(self, session):  # pragma: no cover - scaffold never opened one
        self.closed.append(session)


def test_offline_create_unchanged(tmp_path):
    res = create("555 呼吸灯", tmp_path / "p1", CFG,
                 adapter=None, use_eda=False)
    assert res.verify.passed is True
    assert res.verify.complete is False
    assert not (tmp_path / "p1" / "project.eprj3").exists()


def test_offline_ignores_adapter(tmp_path):
    res = create("555 呼吸灯", tmp_path / "p1", CFG,
                 adapter=BrokenAdapter(), use_eda=False)
    assert res.verify.passed is True
    assert not (tmp_path / "p1" / "project.eprj3").exists()
    cache = json.loads((tmp_path / "p1" / "parts_cache.json").read_text("utf-8"))
    assert cache["live_checked"] is False


def test_create_with_unavailable_adapter_degrades(tmp_path):
    res = create("555 呼吸灯", tmp_path / "p1", CFG,
                 adapter=UnavailableAdapter(), use_eda=True)
    assert res.verify.passed is True
    assert not (tmp_path / "p1" / "project.eprj3").exists()
    cache = json.loads((tmp_path / "p1" / "parts_cache.json").read_text("utf-8"))
    assert cache["live_checked"] is False
    eda = json.loads((tmp_path / "p1" / "eda.json").read_text("utf-8"))
    assert eda["used_eda"] is False
    assert eda["degraded"] == "adapter_unavailable"
    assert eda["failure"] is None


def test_eda_step_failure_is_visible_and_keeps_artifacts(tmp_path):
    res = create("555 呼吸灯", tmp_path / "p1", CFG,
                 adapter=BrokenAdapter(), use_eda=True)
    # The project still exists (offline artifacts kept for debugging) ...
    assert (tmp_path / "p1" / "board.yaml").exists()
    # ... but it never claims success: no fake pass.
    assert res.verify.passed is False
    names = {c.name: c.status for c in res.verify.checks}
    assert names.get("eda_build") == "fail"
    assert "EDA 工程构建失败" in res.verify.unverified
    eda = json.loads((tmp_path / "p1" / "eda.json").read_text("utf-8"))
    assert eda["used_eda"] is False
    assert "模拟" in eda["failure"]
    # Failed builds still produce a report so the operator can inspect it.
    assert (tmp_path / "p1" / "report.html").exists()


def test_cli_new_flags_parse():
    args = cli.build_parser().parse_args(
        ["new", "555 呼吸灯", "-o", "x", "--offline", "--no-export"])
    assert args.offline is True
    assert args.no_export is True


def test_cli_new_passes_flags_through(tmp_path, monkeypatch, capsys):
    captured = {}

    class FakeVerify:
        passed = True
        to_dict = staticmethod(lambda: {"passed": True, "complete": False,
                                        "rounds": 1, "checks": [],
                                        "findings": [], "repairs": [],
                                        "metrics": {}, "unverified": []})

    class FakeResult:
        verify = FakeVerify()
        eda = None

        def summary(self):
            return {"command": "new",
                    "project": {"root": "x", "instances": 0, "nets": 0,
                                "locked_constraints": 0},
                    "verify": self.verify.to_dict(), "report": "r", "eda": None}

    def fake_create(prompt, out, cfg, **kwargs):
        captured.update(kwargs)
        return FakeResult()

    monkeypatch.setattr(cli, "create", fake_create)
    monkeypatch.setenv("HWAGENT_CONFIG", str(tmp_path / "none.yaml"))
    rc = cli.main(["new", "555 呼吸灯", "-o", str(tmp_path / "p1"),
                   "--offline", "--no-export", "--json"])
    assert rc == 0
    assert captured == {"use_eda": False, "export_artifacts": False}
