import json

import pytest

from hwagent.config import Config
from hwagent.planner import llm
from hwagent.planner import plan as plan_mod


VALID = {
    "schema_version": 1,
    "kind": "spec",
    "spec": {
        "input": {"vin_nominal_v": 5.0, "source": "USB"},
        "loads": [{"name": "LED", "current_ma": 20}],
        "interfaces": [{"kind": "usb", "connector": "USB-C"}],
        "environment": {"temp_c": "0..40"},
        "dimensions": {"max_mm": [30, 20], "layers": 2},
        "cost": {"cny_max": 10},
        "certification": [],
        "mounting": {},
        "lifecycle": {"target": "prototype"},
    },
    "design": {"circuit": "ne555_blinker_v1", "params": {"period_s": 2.0}},
}


def test_llm_accepts_valid_proposal(monkeypatch):
    cfg = Config(base_url="http://x", api_key="k")
    monkeypatch.setattr(llm, "_post_json", lambda *a, **k: ValidResponse(VALID))
    doc = llm.propose("555 呼吸灯", cfg)
    assert doc["design"]["circuit"] == "ne555_blinker_v1"


class ValidResponse(dict):
    pass


def test_llm_retries_then_fails(monkeypatch):
    cfg = Config(base_url="http://x", api_key="k")
    bad = dict(VALID, design={"circuit": "not_a_circuit"})
    calls = {"n": 0}

    def fake(*a, **k):
        calls["n"] += 1
        return bad

    monkeypatch.setattr(llm, "_post_json", fake)
    with pytest.raises(llm.PlannerUnavailable):
        llm.propose("x", cfg)
    assert calls["n"] == 2


def test_llm_rejects_unverified_lcsc(monkeypatch):
    cfg = Config(base_url="http://x", api_key="k")
    bad = dict(VALID, parts=[{"lcsc": "C999999"}])
    monkeypatch.setattr(llm, "_post_json", lambda *a, **k: bad)
    with pytest.raises(llm.PlannerUnavailable):
        llm.propose("x", cfg, catalog_lcsc={"C7707"})


def test_orchestrator_falls_back(monkeypatch):
    cfg = Config(base_url="http://x", api_key="k")
    monkeypatch.setattr(llm, "_post_json", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("down")))
    outcome = plan_mod.plan("555 呼吸灯", cfg)
    assert outcome.source == "rules_fallback"
    assert outcome.audit[-1]["event"] == "rules_fallback"
    assert outcome.doc["design"]["circuit"] == "ne555_blinker_v1"


def test_orchestrator_uses_llm(monkeypatch):
    cfg = Config(base_url="http://x", api_key="k")
    monkeypatch.setattr(llm, "_post_json", lambda *a, **k: VALID)
    outcome = plan_mod.plan("555 呼吸灯", cfg)
    assert outcome.source == "llm"
    assert outcome.audit[0]["event"] == "llm_accepted"


def test_orchestrator_stamps_llm_provenance(monkeypatch):
    cfg = Config(base_url="http://x", api_key="k")
    doc = json.loads(json.dumps(VALID))
    doc.pop("provenance", None)
    monkeypatch.setattr(llm, "_post_json", lambda *a, **k: doc)
    outcome = plan_mod.plan("555 呼吸灯", cfg)
    assert outcome.source == "llm"
    assert outcome.doc["provenance"]["planner"] == "llm"


def test_orchestrator_preserves_existing_provenance(monkeypatch):
    cfg = Config(base_url="http://x", api_key="k")
    doc = json.loads(json.dumps(VALID))
    doc["provenance"] = {"trail": "keep"}
    monkeypatch.setattr(llm, "_post_json", lambda *a, **k: doc)
    outcome = plan_mod.plan("555 呼吸灯", cfg)
    assert outcome.doc["provenance"] == {"trail": "keep", "planner": "llm"}


def test_no_key_uses_fallback():
    outcome = plan_mod.plan("555 呼吸灯", Config())
    assert outcome.source == "rules_fallback"


def test_llm_rejects_unsupported_supply(monkeypatch):
    cfg = Config(base_url="http://x", api_key="k")
    bad = json.loads(json.dumps(VALID))
    bad["spec"]["input"] = {"vin_nominal_v": 12.0, "source": "industrial"}
    calls = {"n": 0}

    def fake(*a, **k):
        calls["n"] += 1
        return bad

    monkeypatch.setattr(llm, "_post_json", fake)
    with pytest.raises(llm.PlannerUnavailable):
        llm.propose("x", cfg, catalog_lcsc={"C7707"})
    assert calls["n"] == 2


def test_transport_error_retries_then_raises(monkeypatch):
    cfg = Config(base_url="http://x", api_key="k")
    calls = {"n": 0}

    def boom(*a, **k):
        calls["n"] += 1
        raise RuntimeError("network down")

    monkeypatch.setattr(llm, "_post_json", boom)
    with pytest.raises(llm.PlannerUnavailable):
        llm.propose("x", cfg)
    assert calls["n"] == 2


def test_lcsc_allowlist_uses_ids_not_part_keys(monkeypatch):
    cfg = Config(base_url="http://x", api_key="k")
    monkeypatch.setattr(llm, "_post_json", lambda *a, **k: VALID)
    # VALID contains no lcsc, so this passes; then a doc with a part key must fail:
    bad = json.loads(json.dumps(VALID))
    bad["parts"] = [{"lcsc": "tlc555_soic8"}]
    monkeypatch.setattr(llm, "_post_json", lambda *a, **k: bad)
    with pytest.raises(llm.PlannerUnavailable):
        llm.propose("x", cfg, catalog_lcsc={"C7707"})


def test_llm_accepts_allowlisted_lcsc(monkeypatch):
    cfg = Config(base_url="http://x", api_key="k")
    doc = json.loads(json.dumps(VALID))
    doc["parts"] = [{"lcsc": "C7707"}]
    monkeypatch.setattr(llm, "_post_json", lambda *a, **k: doc)
    accepted = llm.propose("x", cfg, catalog_lcsc={"C7707"})
    assert accepted["parts"][0]["lcsc"] == "C7707"
