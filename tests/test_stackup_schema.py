"""stackup kind: schema validation, provenance gate, detect_kind ordering."""
import pytest

from conftest import KB
from hwagent.errors import SchemaError
from hwagent.knowledge import loader


def _doc(**over):
    doc = {
        "schema_version": 1, "kind": "stackup", "name": "t",
        "stackup": {"layer_count": 4, "layers": [
            {"layer": 1, "type": "signal"}, {"layer": 2, "type": "plane"}]},
        "source": {"doc": "x", "evidence": "application-note-backed"},
    }
    doc.update(over)
    return doc


def test_reference_stackup_is_valid():
    doc = loader.load_file(str(KB / "stackups" / "fr4_4layer_50r.yaml"))
    assert loader.validate_doc(doc, "stackup")
    assert loader.is_executable(doc, "stackup")


def test_detect_kind_picks_stackup():
    assert loader.detect_kind(_doc()) == "stackup"


def test_board_model_with_stackup_field_stays_board_model():
    """A board-model that carries a stackup section must not be misdetected."""
    doc = {"schema_version": 1, "kind": "board-model", "board": {"name": "b"},
           "stackup": {"layer_count": 4, "layers": []}}
    assert loader.detect_kind(doc) == "board-model"


def test_missing_provenance_rejected():
    doc = _doc()
    doc["source"] = {"doc": "x"}  # no evidence
    with pytest.raises(SchemaError):
        loader.validate_doc(doc, "stackup")
