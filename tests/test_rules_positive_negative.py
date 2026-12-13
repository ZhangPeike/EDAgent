import pytest
from rule_cases import CASES

from conftest import RULES
from hwagent.board import BoardModel
from hwagent.knowledge import loader
from hwagent.knowledge.checks import run_op

RULES_LIST = loader.load_rules([str(RULES)])


@pytest.mark.parametrize("rule", RULES_LIST, ids=[r["id"] for r in RULES_LIST])
def test_rule_has_pos_and_neg(rule):
    rid = rule["id"]
    assert rid in CASES, f"missing pos/neg cases for {rid}"
    pos, neg = CASES[rid]
    op = rule["check"]["op"]
    params = rule["check"].get("params", {})
    assert run_op(op, BoardModel(pos), params) == [], f"{rid}: positive board should pass"
    assert len(run_op(op, BoardModel(neg), params)) >= 1, f"{rid}: negative board should fail"
