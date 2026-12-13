import json

from conftest import FIX, KB, RULES
from hwagent import cli
from hwagent.verify.loop import VerifyResult


def _fake_verify_result():
    return VerifyResult(passed=True, complete=False, rounds=1, checks=[],
                        findings=[], repairs=[], metrics={},
                        unverified=["ERC (嘉立创EDA)"], final_selection=None)


def _eprj3(project):
    folder = project.root / "project.eprj3"
    folder.mkdir()
    (folder / "p.eprj3").write_text("{}", encoding="utf-8")
    return folder


def test_version_exits_zero():
    try:
        cli.main(["--version"])
    except SystemExit as e:
        assert e.code == 0
        return
    raise AssertionError("--version should SystemExit")


def test_rules_json(capsys):
    rc = cli.main(["rules", "--rules", str(RULES), "--json"])
    assert rc == 0
    d = json.loads(capsys.readouterr().out)
    assert d["count"] == 25


def test_validate_knowledge_json(capsys):
    rc = cli.main(["validate", str(KB), "--json"])
    assert rc == 0
    d = json.loads(capsys.readouterr().out)
    assert d["summary"]["invalid"] == 0
    assert d["summary"]["total"] >= 13


def test_check_555_pass(capsys):
    rc = cli.main(["check", str(FIX / "boards/555_breathing_led.board.yaml"),
                   "--rules", str(RULES), "--json"])
    assert rc == 0
    d = json.loads(capsys.readouterr().out)
    assert d["summary"]["pass"] is True


def test_check_injected_fail(capsys):
    rc = cli.main(["check", str(FIX / "boards/injected/555_missing_decoupling.board.yaml"),
                   "--rules", str(RULES), "--json"])
    assert rc == 1
    d = json.loads(capsys.readouterr().out)
    assert d["summary"]["pass"] is False


def test_cmd_verify_drives_editor(tmp_path, monkeypatch, capsys):
    from test_verify import CAT_PATH, _fresh_project

    p = _fresh_project(tmp_path)
    _eprj3(p)
    seen = {}

    class FakeAdapter:
        available = True

        def __init__(self):
            self.opened = None
            self.closed = None

        def open(self, path):
            self.opened = path
            return "s1"

        def close(self, session):
            self.closed = session

    fake = FakeAdapter()
    monkeypatch.setattr("hwagent.eda.lceda.LcedaAdapter", lambda: fake)

    def fake_verify(project, rules, catalog, **kwargs):
        seen.update(kwargs)
        return _fake_verify_result()

    monkeypatch.setattr(cli, "verify_project", fake_verify)
    rc = cli.main(["verify", str(p.root), "--json",
                   "--rules", str(RULES), "--catalog", str(CAT_PATH)])

    assert rc == 0
    assert seen["adapter"] is fake
    assert seen["eda_project"] is not None
    assert seen["eda_project"].session == "s1"
    assert fake.opened is not None
    assert fake.closed == "s1"
    payload = json.loads(capsys.readouterr().out)
    assert payload["eda"] is True


def test_cmd_verify_offline_bypasses_editor(tmp_path, monkeypatch, capsys):
    from test_verify import CAT_PATH, _fresh_project

    p = _fresh_project(tmp_path)
    _eprj3(p)
    seen = {}

    class Boom:
        def __init__(self):
            raise AssertionError("offline verify must not construct the adapter")

    monkeypatch.setattr("hwagent.eda.lceda.LcedaAdapter", Boom)

    def fake_verify(project, rules, catalog, **kwargs):
        seen.update(kwargs)
        return _fake_verify_result()

    monkeypatch.setattr(cli, "verify_project", fake_verify)
    rc = cli.main(["verify", str(p.root), "--json", "--offline",
                   "--rules", str(RULES), "--catalog", str(CAT_PATH)])

    assert rc == 0
    assert seen.get("adapter") is None
    assert seen.get("eda_project") is None
    payload = json.loads(capsys.readouterr().out)
    assert payload["eda"] is False
    assert payload["eda_status"] == "offline"


def test_stub_returns_3():
    assert cli.main(["sim", "projects/x"]) == 3


def test_no_command_returns_2():
    assert cli.main([]) == 2
