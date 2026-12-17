from conftest import RULES
from hwagent.knowledge import loader


def test_catalog_groups_and_executable():
    rules = loader.load_rules([str(RULES)])
    groups = {r["group"] for r in rules}
    assert groups == {"decoupling", "level", "pullup", "timer", "uart", "power", "spi", "hsi"}
    assert len(rules) >= 25
    assert all(loader.is_executable(r, "rule") for r in rules)
