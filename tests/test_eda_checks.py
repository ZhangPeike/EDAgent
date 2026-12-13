import shutil
from pathlib import Path

import pytest

from hwagent.eda.base import EdaCheckResult
from hwagent.eda.checks import run_eda_checks


def test_run_eda_checks_fake():
    class Fake:
        def __init__(self):
            self.available = True
        def invoke(self, session, js, timeout_ms=120000):
            return {
                "erc_ok": True, "erc_rules": [], "erc_count": 0,
                "drc_ok": True, "drc_count": 0, "drc_details": [],
                "dfm_ok": None, "dfm_error": "private build only",
                "rats": [],
                "pads": {"U1": {"1": "GND", "2": "+5V"}},
            }

    class Eda:
        session = "s1"

    board = {"instances": {"U1": {}},
             "nets": {"GND": ["U1.1"], "+5V": ["U1.2"]}}
    checks = run_eda_checks(Fake(), Eda(), board)
    names = {c.name: c for c in checks}
    assert names["eda_erc"].status() == "pass"
    assert names["eda_drc"].status() == "pass"
    assert names["eda_dfm"].status() == "unverified"
    assert names["eda_netlist_compare"].status() == "pass"
    assert names["eda_ratlines"].status() == "pass"


def test_netlist_mismatch_fails():
    class Fake:
        available = True
        def invoke(self, *a, **k):
            return {"erc_ok": True, "erc_rules": [], "erc_count": 0,
                    "drc_ok": True, "drc_count": 0, "drc_details": [],
                    "dfm_ok": None, "dfm_error": "private",
                    "rats": [], "pads": {"U1": {"1": "+5V", "2": "GND"}}}

    class Eda:
        session = "s1"

    board = {"instances": {"U1": {}},
             "nets": {"GND": ["U1.1"], "+5V": ["U1.2"]}}
    checks = run_eda_checks(Fake(), Eda(), board)
    assert {c.name: c for c in checks}["eda_netlist_compare"].status() == "fail"


@pytest.mark.skipif(shutil.which("lceda-pro") is None,
                    reason="嘉立创EDA CLI 未安装")
def test_eda_checks_live():
    """Full editor checks are exercised by tests/test_eda_e2e.py."""
    pytest.skip("covered by tests/test_eda_e2e.py")
