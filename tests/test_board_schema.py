import pytest

from conftest import FIX, KB
from hwagent.board import load_board
from hwagent.errors import SchemaError
from hwagent.knowledge import loader


def test_load_555_board():
    b = load_board(FIX / "boards/555_breathing_led.board.yaml")
    assert b.doc["board"]["name"] == "555_breathing_led"


def test_board_record_is_not_board_model():
    with pytest.raises(SchemaError):
        load_board(KB / "boards/555_breathing_led.yaml")


def test_invalid_board_model_rejected():
    with pytest.raises(SchemaError):
        loader.validate_doc({"kind": "board-model", "board": {}}, "board-model")
