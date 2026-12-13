import pytest

from conftest import FIX
from hwagent.errors import SchemaError
from hwagent.knowledge import loader
from hwagent.ledger import load_ledger, validate_ledger


def test_valid_spec():
    loader.validate_doc(loader.load_file(FIX / "spec/valid_spec.yaml"), "spec")


def test_valid_ledger():
    validate_ledger(load_ledger(FIX / "ledger/valid_constraints.yaml"))


def test_bad_spec_rejected():
    with pytest.raises(SchemaError):
        loader.validate_doc({"kind": "spec", "spec": {"input": {}}}, "spec")


def test_bad_ledger_rejected():
    with pytest.raises(SchemaError):
        loader.validate_doc({"kind": "ledger", "constraints": [{"id": "X"}]}, "ledger")
