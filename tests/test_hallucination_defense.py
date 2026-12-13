from conftest import FIX, RULES
from hwagent import cli
from hwagent.board import load_board
from hwagent.knowledge import loader
from hwagent.knowledge.defense import validate_proposal


def _rules():
    return loader.load_rules([str(RULES)])


def test_fake_rule_rejected():
    assert validate_proposal({"claim_type": "rule", "rule_id": "FAKE-999"}, _rules())


def test_valid_rule_accepted():
    assert validate_proposal({"claim_type": "rule", "rule_id": "DEC-001"}, _rules()) == []


def test_fake_part_rejected():
    errs = validate_proposal({"claim_type": "part", "lcsc": "C000000"}, _rules(),
                             known_lcsc=["C16581"])
    assert errs


def test_fake_net_rejected():
    board = load_board(FIX / "boards/555_breathing_led.board.yaml")
    errs = validate_proposal({"claim_type": "net", "net": {"name": "X", "members": ["U9.1"]}},
                             _rules(), board)
    assert errs


def test_cli_rejects_fake_rule(capsys):
    rc = cli.main(["validate", str(FIX / "proposals/fake_rule.json"),
                   "--kind", "proposal", "--rules", str(RULES)])
    assert rc == 1
