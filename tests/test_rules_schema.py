import pytest

from conftest import RULES
from hwagent.errors import SchemaError
from hwagent.knowledge import loader


def test_load_all_rules():
    rules = loader.load_rules([str(RULES)])
    assert len(rules) == 25


def test_unknown_op_rejected():
    doc = {
        "kind": "rule", "id": "XXX-001", "group": "test", "applies_to": ["net"],
        "source": {"doc": "x"}, "evidence": "datasheet-backed",
        "verification_status": "tested", "check": {"op": "no_such_op"},
    }
    with pytest.raises(SchemaError):
        loader.validate_doc(doc, "rule")


def test_missing_field_rejected():
    doc = {"kind": "rule", "id": "XXX-002", "group": "test", "applies_to": ["net"],
           "evidence": "datasheet-backed", "verification_status": "tested",
           "check": {"op": "level_pairs"}}  # no source
    with pytest.raises(SchemaError):
        loader.validate_doc(doc, "rule")
