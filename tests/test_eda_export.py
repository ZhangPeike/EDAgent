import json
import re
import shutil
from pathlib import Path

import pytest

from hwagent.eda.base import EdaError
from hwagent.eda.export import EXPORT_JS, export_all

ALL_NAMES = ("gerber.zip", "bom.xlsx", "pick-and-place.xlsx",
             "board.step", "pcb-2d.png")
ALL_KEYS = ("gerber", "bom", "bom", "gerber", "shots")


class FakeExportAdapter:
    """Records the invoke call; simulates the editor's saved-file side effects."""

    def __init__(self, saved=None, errors=None, files=None):
        self.saved = saved if saved is not None else [
            {"name": n, "size": 10} for n in ALL_NAMES]
        self.errors = errors or []
        self.files = files if files is not None else list(zip(ALL_KEYS, ALL_NAMES))
        self.calls = []

    def invoke(self, session, js, timeout_ms=120_000):
        self.calls.append({"session": session, "js": js, "timeout_ms": timeout_ms})
        m = re.search(r"const DIRS = (\{.*?\});", js)
        dirs = json.loads(m.group(1))
        for key, name in self.files:
            (Path(dirs[key]) / name).write_bytes(b"x")
        return {"saved": self.saved, "errors": self.errors}


def _project(tmp_path: Path, netlist=None) -> Path:
    root = tmp_path / "projects" / "x"
    root.mkdir(parents=True)
    (root / "project.json").write_text(
        json.dumps({"schema_version": 1, "name": "x", "prompt": "p",
                    "created_at": "2026-01-01T00:00:00+00:00"}),
        encoding="utf-8")
    if netlist is not None:
        (root / "netlist.json").write_text(
            json.dumps(netlist, ensure_ascii=False), encoding="utf-8")
    return root


def test_export_js_contains_required_files():
    assert "getGerberFile" in EXPORT_JS
    assert "getBomFile" in EXPORT_JS
    assert "getPickAndPlaceFile" in EXPORT_JS
    assert "get3DFile" in EXPORT_JS
    assert "saveFileToFileSystem" in EXPORT_JS
    assert "getCurrentRenderedAreaImage" in EXPORT_JS
    assert "activateDocument" in EXPORT_JS


def test_export_all_creates_dirs_and_reports_saved(tmp_path):
    adapter = FakeExportAdapter()
    root = tmp_path / "proj"
    out = export_all(adapter, type("Eda", (), {"session": "s1"})(), root)

    assert {s["name"] for s in out["saved"]} == set(ALL_NAMES)
    for d in ("gerber", "bom", "screenshots"):
        assert (root / d).is_dir()
    call = adapter.calls[0]
    assert call["session"] == "s1"
    assert call["timeout_ms"] == 300_000
    assert str((root / "gerber").resolve()) in call["js"]
    assert str((root / "bom").resolve()) in call["js"]
    assert str((root / "screenshots").resolve()) in call["js"]
    for name in ALL_NAMES:
        assert name in call["js"]


def test_export_all_fails_when_artifact_missing(tmp_path):
    adapter = FakeExportAdapter(saved=[{"name": "gerber.zip", "size": 1}],
                                files=[("gerber", "gerber.zip")])
    with pytest.raises(EdaError) as e:
        export_all(adapter, type("Eda", (), {"session": "s1"})(), tmp_path / "proj")
    msg = str(e.value)
    assert "导出失败" in msg
    for missing in ("bom.xlsx", "pick-and-place.xlsx", "board.step", "pcb-2d.png"):
        assert missing in msg


def test_export_all_missing_artifacts_raises_eda_error(tmp_path):
    """A fake adapter that saved nothing is a domain failure, not RuntimeError."""
    adapter = FakeExportAdapter(saved=[], files=[])
    with pytest.raises(EdaError):
        export_all(adapter, type("Eda", (), {"session": "s1"})(),
                   tmp_path / "proj")


def test_export_all_fails_when_saved_file_absent_on_disk(tmp_path):
    adapter = FakeExportAdapter(files=[])  # editor claims success, wrote nothing
    with pytest.raises(EdaError) as e:
        export_all(adapter, type("Eda", (), {"session": "s1"})(), tmp_path / "proj")
    assert "gerber.zip" in str(e.value)


def test_export_all_rejects_zero_size_artifact(tmp_path):
    class Empty(FakeExportAdapter):
        def invoke(self, session, js, timeout_ms=120_000):
            m = re.search(r"const DIRS = (\{.*?\});", js)
            dirs = json.loads(m.group(1))
            for key, name in self.files:
                (Path(dirs[key]) / name).write_bytes(b"")
            return {"saved": self.saved, "errors": []}

    with pytest.raises(EdaError) as e:
        export_all(Empty(), type("Eda", (), {"session": "s1"})(),
                   tmp_path / "proj")
    assert "gerber.zip" in str(e.value)


def test_export_all_clears_stale_targets(tmp_path):
    root = tmp_path / "proj"
    (root / "bom").mkdir(parents=True)
    stale = root / "bom" / "bom.xlsx"
    stale.write_bytes(b"old artifact")
    adapter = FakeExportAdapter(saved=[{"name": "gerber.zip", "size": 1}],
                                files=[("gerber", "gerber.zip")])
    with pytest.raises(EdaError) as e:
        export_all(adapter, type("Eda", (), {"session": "s1"})(), root)
    assert "bom.xlsx" in str(e.value)
    assert not stale.exists()


def test_export_all_fails_on_editor_error(tmp_path):
    adapter = FakeExportAdapter(errors=["step: boom"])
    with pytest.raises(EdaError) as e:
        export_all(adapter, type("Eda", (), {"session": "s1"})(), tmp_path / "proj")
    assert "step: boom" in str(e.value)


def test_export_all_fails_on_non_dict_payload(tmp_path):
    class Bad:
        def invoke(self, *a, **k):
            return None

    with pytest.raises(EdaError):
        export_all(Bad(), type("Eda", (), {"session": "s1"})(), tmp_path / "proj")


def test_cli_export_offline_fallback(tmp_path, capsys):
    from hwagent import cli

    root = _project(tmp_path, netlist={"nets": {"VCC": ["R1.1", "D1.1"]}})
    rc = cli.main(["export", str(root), "--all", "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["eda"] is False
    assert payload["netlist"] == "netlist.protel"
    assert payload["unverified"]
    text = (root / "netlist.protel").read_text(encoding="utf-8")
    assert "(VCC R1 1 D1 1)" in text
    assert not any("netlist.json" in u for u in payload["unverified"])


def test_cli_export_offline_missing_netlist_is_flagged(tmp_path, capsys):
    from hwagent import cli

    root = _project(tmp_path)  # no netlist.json
    rc = cli.main(["export", str(root), "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert any("netlist.json 缺失或为空" in u for u in payload["unverified"])
    assert (root / "netlist.protel").is_file()


def test_cli_export_live_failure_is_nonzero(tmp_path, monkeypatch, capsys):
    from hwagent import cli
    from hwagent.eda.lceda import LcedaAdapter

    root = _project(tmp_path)
    (root / "project.eprj3").mkdir()
    (root / "project.eprj3" / "x.eprj3").write_text("{}")
    monkeypatch.setattr(LcedaAdapter, "available", property(lambda self: True))
    monkeypatch.setattr(LcedaAdapter, "open", lambda self, path: "s1")
    monkeypatch.setattr(LcedaAdapter, "close", lambda self, session: None)
    monkeypatch.setattr(LcedaAdapter, "invoke",
                        lambda self, session, js, timeout_ms=120_000:
                        {"saved": [], "errors": ["gerber: boom"]})
    rc = cli.main(["export", str(root), "--all", "--json"])
    assert rc == 1
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert payload["command"] == "export"
    assert "导出失败" in payload["error"] and "gerber: boom" in payload["error"]
    assert "导出失败" in captured.err and "gerber: boom" in captured.err


def test_cli_export_open_failure_emits_json(tmp_path, monkeypatch, capsys):
    from hwagent import cli
    from hwagent.eda.lceda import LcedaAdapter

    root = _project(tmp_path)
    (root / "project.eprj3").mkdir()
    (root / "project.eprj3" / "x.eprj3").write_text("{}")

    def boom(self, path):
        raise EdaError("open boom")

    closed = []
    monkeypatch.setattr(LcedaAdapter, "available", property(lambda self: True))
    monkeypatch.setattr(LcedaAdapter, "open", boom)
    monkeypatch.setattr(LcedaAdapter, "close",
                        lambda self, session: closed.append(session))
    rc = cli.main(["export", str(root), "--all", "--json"])
    assert rc == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload == {"command": "export", "error": "open boom"}
    assert closed == []  # no session was opened, so close must not run


def test_cli_export_live_success(tmp_path, monkeypatch, capsys):
    from hwagent import cli
    from hwagent.eda.lceda import LcedaAdapter

    root = _project(tmp_path)
    (root / "project.eprj3").mkdir()
    (root / "project.eprj3" / "x.eprj3").write_text("{}")
    fake = FakeExportAdapter()
    monkeypatch.setattr(LcedaAdapter, "available", property(lambda self: True))
    monkeypatch.setattr(LcedaAdapter, "open", lambda self, path: "s1")
    monkeypatch.setattr(LcedaAdapter, "close", lambda self, session: None)
    monkeypatch.setattr(LcedaAdapter, "invoke",
                        lambda self, session, js, timeout_ms=120_000:
                        fake.invoke(session, js, timeout_ms))
    rc = cli.main(["export", str(root), "--all", "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["eda"] is True
    assert {s["name"] for s in payload["saved"]} == set(ALL_NAMES)
    for name in ALL_NAMES:
        assert list(root.rglob(name)), name


@pytest.mark.skipif(shutil.which("lceda-pro") is None,
                    reason="嘉立创EDA CLI 未安装")
def test_export_live(tmp_path):
    pytest.skip("covered by tests/test_eda_e2e.py")
