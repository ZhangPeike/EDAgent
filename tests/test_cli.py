import json

from conftest import FIX, KB, RULES
from hwagent import cli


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


def test_stub_returns_3():
    assert cli.main(["export", "projects/x"]) == 3


def test_no_command_returns_2():
    assert cli.main([]) == 2
