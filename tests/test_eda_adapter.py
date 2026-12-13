import json

import pytest

from hwagent.eda.base import EdaCheckResult, EdaError
from hwagent.eda.lceda import LcedaAdapter, _parse_envelope


class FakeRunner:
    def __init__(self, values):
        self.values = list(values)
        self.calls = []

    def __call__(self, args, timeout, env):
        self.calls.append((args, timeout, env))
        return 0, json.dumps({"ok": True, "value": self.values.pop(0)}), ""


def test_parse_envelope_skips_noise():
    out = "warning: noise\n{\"ok\":true,\"value\":42}\n"
    assert _parse_envelope(out)["value"] == 42


def test_open_uses_eprj3_file_and_clean_env(tmp_path, monkeypatch):
    f = tmp_path / "x.eprj3"
    f.write_text("{}")
    runner = FakeRunner([{"sessionId": "s1"}])
    monkeypatch.setenv("ELECTRON_RUN_AS_NODE", "1")
    a = LcedaAdapter(runner=runner)
    assert a.open(f) == "s1"
    args, timeout, env = runner.calls[0]
    assert "--path" in args and str(f) in args
    assert "ELECTRON_RUN_AS_NODE" not in env


def test_invoke_uses_code_file_and_returns_value(tmp_path):
    runner = FakeRunner([{"ok": True, "total": 0}])
    a = LcedaAdapter(runner=runner)
    assert a.invoke("s1", "return 1;") == {"ok": True, "total": 0}
    args, _, _ = runner.calls[0]
    assert "--code-file" in args and "--session" in args
    assert args[args.index("--ext-uuid") + 1] == "eda"


def test_runner_receives_timeout_in_seconds(tmp_path):
    f = tmp_path / "x.eprj3"
    f.write_text("{}")
    runner = FakeRunner([{"sessionId": "s1"}, {"ok": True}])
    a = LcedaAdapter(runner=runner)  # default 120_000 ms
    a.open(f)
    assert runner.calls[0][1] == 120.0
    a.invoke("s1", "return 1;", timeout_ms=120_000)
    assert runner.calls[1][1] == 135.0


def test_invoke_maps_error_envelope():
    def runner(args, timeout, env):
        return 0, json.dumps({"ok": False, "error": {"code": "INVALID_ARGS",
                                                     "message": "bad"}}), ""

    a = LcedaAdapter(runner=runner)
    with pytest.raises(EdaError) as e:
        a.invoke("s1", "return 1;")
    assert "INVALID_ARGS" in str(e.value)


def test_close_is_best_effort():
    def runner(args, timeout, env):
        return 1, "", "boom"

    a = LcedaAdapter(runner=runner)
    a.close("s1")  # no raise


def test_available_checks_binary(monkeypatch):
    monkeypatch.setattr("shutil.which", lambda b: None)
    assert LcedaAdapter().available is False


def test_check_result_status():
    assert EdaCheckResult("x", True).status() == "pass"
    assert EdaCheckResult("x", False).status() == "fail"
    assert EdaCheckResult("x", None).status() == "unverified"
