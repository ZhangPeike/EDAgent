"""verification-record kind: schema + honesty discipline."""
import pytest

from conftest import KB
from hwagent.errors import SchemaError
from hwagent.knowledge import loader, verification


def _item(**over):
    item = {"stage": "post_fab", "item": "tdr_impedance", "method": "TDR",
            "result": "not_run", "status": "not_run", "evidence": "proposed"}
    item.update(over)
    return item


def _doc(items):
    return {
        "schema_version": 1, "kind": "verification-record", "board": "b",
        "verification": items,
        "source": {"doc": "x", "evidence": "verified-by-build"},
    }


def test_reference_record_is_valid_and_honest():
    doc = loader.load_file(str(KB / "verification" / "555_breathing_led_post_fab.yaml"))
    assert loader.validate_doc(doc, "verification-record")
    assert verification.validate_record(doc) == []


def test_not_run_cannot_pass():
    doc = _doc([_item(result="pass", status="not_run")])
    errs = verification.validate_record(doc)
    assert any("must be not_run" in e for e in errs)


def test_pass_needs_run_and_executable_evidence():
    doc = _doc([_item(result="pass", status="run", evidence="proposed")])
    errs = verification.validate_record(doc)
    assert any("executable evidence" in e for e in errs)

    ok = _doc([_item(result="pass", status="run", evidence="verified-by-build")])
    assert verification.validate_record(ok) == []


def test_fail_needs_run():
    doc = _doc([_item(result="fail", status="not_run")])
    assert any("result=fail" in e for e in verification.validate_record(doc))


def test_assert_valid_record_raises():
    with pytest.raises(SchemaError):
        verification.assert_valid_record(_doc([_item(result="pass", status="not_run")]))


def test_schema_rejects_bad_stage():
    doc = _doc([_item(stage="bogus")])
    with pytest.raises(SchemaError):
        loader.validate_doc(doc, "verification-record")
