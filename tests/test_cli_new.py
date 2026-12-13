import json

from hwagent import cli


def test_new_json(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("HWAGENT_CONFIG", str(tmp_path / "none.yaml"))
    rc = cli.main(["new", "5V USB 555 呼吸灯，板子 30x20mm，成本 10 元",
                   "-o", str(tmp_path / "p1"), "--json", "--no-llm", "--offline"])
    out = json.loads(capsys.readouterr().out)
    assert rc == 0
    assert out["command"] == "new"
    assert out["project"]["instances"] == 14
    assert out["verify"]["passed"] is True
    assert out["verify"]["complete"] is False
    assert (tmp_path / "p1" / "board.yaml").exists()
    assert (tmp_path / "p1" / "report.html").exists()


def test_status_and_board(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("HWAGENT_CONFIG", str(tmp_path / "none.yaml"))
    cli.main(["new", "555 呼吸灯", "-o", str(tmp_path / "p1"), "--no-llm", "--offline"])
    capsys.readouterr()
    assert cli.main(["status", str(tmp_path / "p1"), "--json"]) == 0
    s = json.loads(capsys.readouterr().out)
    assert s["has_board"] is True
    assert cli.main(["board", str(tmp_path / "p1"), "--json"]) == 0
    b = json.loads(capsys.readouterr().out)
    assert b["instances"] == 14


def test_parts_json(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("HWAGENT_CONFIG", str(tmp_path / "none.yaml"))
    assert cli.main(["parts", "--lcsc", "C2977777", "--json"]) == 0
    d = json.loads(capsys.readouterr().out)
    assert d["part"]["mpn"] == "CH340N"
    assert d["part"]["price_source"] == "estimate"


def test_restore_command(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("HWAGENT_CONFIG", str(tmp_path / "none.yaml"))
    cli.main(["new", "555 呼吸灯", "-o", str(tmp_path / "p1"), "--no-llm", "--offline"])
    capsys.readouterr()
    from hwagent.safety import checkpoint
    ck = checkpoint(tmp_path / "p1", "manual")
    (tmp_path / "p1" / "board.yaml").write_text("broken: true\n")
    assert cli.main(["restore", str(tmp_path / "p1"), "--to", str(ck), "--json"]) == 0
    assert "instances" in (tmp_path / "p1" / "board.yaml").read_text()
