import shutil

import pytest

from hwagent.eda.checks import run_eda_checks
from hwagent.verify.loop import verify_project

from test_verify import CAT, RULES, _fresh_project


class Fake:
    def __init__(self, result):
        self.available = True
        self.result = result
        self.calls = []

    def invoke(self, session, js, timeout_ms=120000):
        self.calls.append(session)
        return self.result


class Eda:
    session = "s1"


def _raw_for(board, **overrides):
    """Build a passing editor payload whose pads mirror the board nets."""
    pads = {}
    for net, members in (board.get("nets") or {}).items():
        for m in members:
            ref, sep, pin = m.partition(".")
            if sep and pin:
                pads.setdefault(ref, {})[pin] = net
    # The PCB identity map mirrors the board's LCSC assignments so the default
    # payload passes; a mismatch test overrides ``parts`` explicitly.
    parts = {}
    for ref, inst in (board.get("instances") or {}).items():
        if isinstance(inst, dict) and inst.get("lcsc"):
            parts[ref] = {"supplierId": inst["lcsc"]}
    raw = {"erc_ok": True, "erc_rules": [], "erc_count": 0,
           "drc_ok": True, "drc_count": 0, "drc_details": [],
           "dfm_ok": None, "dfm_error": "private build only",
           "rats": [], "pads": pads, "parts": parts, "errors": []}
    raw.update(overrides)
    return raw


def _verify_with(tmp_path, **overrides):
    p = _fresh_project(tmp_path)
    board = p.read_doc("board")
    adapter = Fake(_raw_for(board, **overrides))
    result = verify_project(p, [str(RULES)], CAT,
                            adapter=adapter, eda_project=Eda())
    return result, adapter


def test_run_eda_checks_fake():
    adapter = Fake(_raw_for(
        {"instances": {"U1": {}},
         "nets": {"GND": ["U1.1"], "+5V": ["U1.2"]}}))
    checks = run_eda_checks(
        adapter, Eda(),
        {"instances": {"U1": {}}, "nets": {"GND": ["U1.1"], "+5V": ["U1.2"]}})
    names = {c.name: c for c in checks}
    assert names["eda_erc"].status() == "pass"
    assert names["eda_drc"].status() == "pass"
    assert names["eda_dfm"].status() == "unverified"
    assert names["eda_netlist_compare"].status() == "pass"
    assert names["eda_ratlines"].status() == "pass"


def test_netlist_mismatch_fails():
    adapter = Fake(_raw_for(
        {"instances": {"U1": {}},
         "nets": {"GND": ["U1.1"], "+5V": ["U1.2"]}},
        pads={"U1": {"1": "+5V", "2": "GND"}}))
    checks = run_eda_checks(
        adapter, Eda(),
        {"instances": {"U1": {}}, "nets": {"GND": ["U1.1"], "+5V": ["U1.2"]}})
    assert {c.name: c for c in checks}["eda_netlist_compare"].status() == "fail"


def test_netlist_spurious_copper_and_unknown_ref_fail():
    board = {"instances": {"U1": {}}, "nets": {"GND": ["U1.1"]}}
    checks = run_eda_checks(
        Fake(_raw_for(board, pads={
            "U1": {"1": "GND", "2": "+5V"},   # pin 2 tied to an undeclared net
            "U2": {"1": "GND"},               # ref absent from board model
        })), Eda(), board)
    result = {c.name: c for c in checks}["eda_netlist_compare"]
    assert result.status() == "fail"
    text = " ".join(str(d) for d in result.details)
    assert "U1" in text and "U2" in text


def test_component_supplier_mismatch_fails():
    """A cost swap persisted only to board.yaml must fail the PCB compare."""
    board = {"instances": {"R4": {"lcsc": "C25744"}},
             "nets": {"GND": ["R4.1"]}}
    raw = _raw_for(board,
                   parts={"R4": {"supplierId": "C4046643"}})
    checks = {c.name: c for c in run_eda_checks(Fake(raw), Eda(), board)}
    result = checks["eda_netlist_compare"]
    assert result.status() == "fail"
    text = " ".join(str(d) for d in result.details)
    assert "R4" in text and "C25744" in text and "C4046643" in text


def test_component_missing_on_pcb_fails():
    board = {"instances": {"R4": {"lcsc": "C25744"}},
             "nets": {"GND": ["R4.1"]}}
    raw = _raw_for(board, parts={})
    checks = {c.name: c for c in run_eda_checks(Fake(raw), Eda(), board)}
    assert checks["eda_netlist_compare"].status() == "fail"


def test_netlist_error_alone_is_known_and_drc_passes():
    """The headless importChanges no-op surfaces as unverified, not a DRC fail."""
    board = {"instances": {"U1": {}}, "nets": {"GND": ["U1.1"]}}
    raw = _raw_for(
        board, drc_ok=False, drc_count=1,
        drc_details=[{"group": "Netlist Error", "type": "NETLIST",
                      "net": None}])
    checks = {c.name: c for c in run_eda_checks(Fake(raw), Eda(), board)}
    assert checks["eda_drc"].status() == "pass"
    assert checks["eda_netlist_error"].status() == "unverified"
    drc_details = checks["eda_drc"].details
    known = [d for d in drc_details
             if isinstance(d, dict) and "known_headless_netlist_error" in d]
    assert known and known[0]["known_headless_netlist_error"] == 1
    assert "importChanges" in known[0]["note"]
    # The separate check is never counted as a pass.
    assert checks["eda_netlist_error"].status() == "unverified"


def test_erc_warning_only_passes_and_is_recorded():
    """Strict ERC counts warnings as fail; verbose type filtering must not.

    ``ATTRMATCHCODE`` on the CH340N symbol is a ``warn`` entry, so the ERC
    gate passes while the warning stays visible in the check details.
    """
    board = {"instances": {"U1": {}}, "nets": {"GND": ["U1.1"]}}
    raw = _raw_for(board, erc_ok=False, erc_errors=0, erc_warnings=1,
                   erc_rules=["ATTRMATCHCODE"], erc_count=1)
    checks = {c.name: c for c in run_eda_checks(Fake(raw), Eda(), board)}
    assert checks["eda_erc"].status() == "pass"
    detail = checks["eda_erc"].details[0]
    assert detail["warnings"] == 1
    assert detail["errors"] == 0
    assert "ATTRMATCHCODE" in detail["rules"]


def test_erc_error_count_overrides_stale_boolean():
    """A verbose error must fail even if a stale ``erc_ok`` says otherwise."""
    board = {"instances": {"U1": {}}, "nets": {"GND": ["U1.1"]}}
    raw = _raw_for(board, erc_ok=True, erc_errors=1, erc_warnings=0)
    checks = {c.name: c for c in run_eda_checks(Fake(raw), Eda(), board)}
    assert checks["eda_erc"].status() == "fail"


def test_clearance_error_fails_drc():
    board = {"instances": {"U1": {}}, "nets": {"GND": ["U1.1"]}}
    raw = _raw_for(
        board, drc_ok=False, drc_count=1,
        drc_details=[{"group": "Clearance", "type": "TRACK",
                      "net": "+5V"}])
    checks = {c.name: c for c in run_eda_checks(Fake(raw), Eda(), board)}
    assert checks["eda_drc"].status() == "fail"
    assert "eda_netlist_error" not in checks


def test_drc_groups_summary_uncaps_netlist_count():
    """Netlist errors beyond the detail cap are still reported via drc_groups."""
    board = {"instances": {}, "nets": {}}
    raw = _raw_for(board, drc_ok=False, drc_count=60,
                   drc_details=[{"group": "Netlist Error", "type": "N"}],
                   drc_groups={"Netlist Error": 60})
    checks = {c.name: c for c in run_eda_checks(Fake(raw), Eda(), board)}
    assert checks["eda_drc"].status() == "pass"
    known = next(d for d in checks["eda_netlist_error"].details
                 if isinstance(d, dict) and "known_headless_netlist_error" in d)
    assert known["known_headless_netlist_error"] == 60


def test_drc_non_numeric_group_is_an_other_error():
    """A malformed group count must not read as a clean DRC."""
    board = {"instances": {}, "nets": {}}
    raw = _raw_for(board, drc_ok=True, drc_count=0,
                   drc_details=[],
                   drc_groups={"Clearance": "many"})
    checks = {c.name: c for c in run_eda_checks(Fake(raw), Eda(), board)}
    assert checks["eda_drc"].status() == "fail"
    assert "eda_netlist_error" not in checks


def test_dfm_without_wellformed_verdict_is_unverified():
    raw = _raw_for({"instances": {}, "nets": {}})
    del raw["dfm_ok"]              # e.g. checkDfm returned {} / an exception
    checks = run_eda_checks(Fake(raw), Eda(), {"instances": {}, "nets": {}})
    assert {c.name: c for c in checks}["eda_dfm"].status() == "unverified"


def test_missing_ratlines_are_unverified_not_pass():
    raw = _raw_for({"instances": {}, "nets": {}})
    del raw["rats"]                # editor block failed before getRatlines
    checks = run_eda_checks(Fake(raw), Eda(), {"instances": {}, "nets": {}})
    assert {c.name: c for c in checks}["eda_ratlines"].status() == "unverified"


def test_errors_surface_in_check_details():
    board = {"instances": {"U1": {}}, "nets": {"GND": ["U1.1"]}}
    raw = _raw_for(board, erc_ok=False,
                   errors=["erc: boom", "drc: pcb boom"])
    checks = {c.name: c for c in run_eda_checks(Fake(raw), Eda(), board)}
    assert any("boom" in str(d) for d in checks["eda_erc"].details)
    assert any("pcb boom" in str(d) for d in checks["eda_drc"].details)


def test_verify_appends_eda_and_clears_passed_labels(tmp_path):
    result, adapter = _verify_with(tmp_path)
    assert adapter.calls == ["s1"]
    names = [c.name for c in result.checks]
    for name in ("eda_erc", "eda_drc", "eda_dfm",
                 "eda_netlist_compare", "eda_ratlines"):
        assert name in names
    assert result.passed is True
    assert "ERC (嘉立创EDA)" not in result.unverified
    assert "DRC (嘉立创EDA)" not in result.unverified
    # DFM stayed unverified: exactly the Chinese label, no machine name.
    assert result.unverified.count("DFM (嘉立创EDA)") == 1
    assert "eda_dfm" not in result.unverified
    assert result.complete is False   # Gerber/BOM export is still unverified
    eda_erc = next(c for c in result.checks if c.name == "eda_erc")
    assert eda_erc.status == "pass"
    assert all(isinstance(d, str) for d in eda_erc.details)


def test_verify_erc_failure_sets_passed_false(tmp_path):
    result, _ = _verify_with(tmp_path, erc_ok=False)
    assert result.passed is False
    erc = next(c for c in result.checks if c.name == "eda_erc")
    assert erc.status == "fail"
    assert "ERC (嘉立创EDA)" not in result.unverified


def test_verify_ratline_failure_sets_passed_false(tmp_path):
    result, _ = _verify_with(tmp_path, rats=["GND"])
    assert result.passed is False
    rats = next(c for c in result.checks if c.name == "eda_ratlines")
    assert rats.status == "fail"
    assert "未布通飞线" not in result.unverified


def test_verify_schema_failure_skips_eda_and_never_invokes(tmp_path):
    p = _fresh_project(tmp_path)
    req = p.read_doc("requirements")
    del req["spec"]
    p.write_doc("requirements", req)
    adapter = Fake(_raw_for(p.read_doc("board")))
    result = verify_project(p, [str(RULES)], CAT,
                            adapter=adapter, eda_project=Eda())
    assert adapter.calls == []
    assert result.passed is False
    assert "ERC (嘉立创EDA)" in result.unverified


@pytest.mark.skipif(shutil.which("lceda-pro") is None,
                    reason="嘉立创EDA CLI 未安装")
def test_eda_checks_live():
    """Full editor checks are exercised by tests/test_eda_e2e.py."""
    pytest.skip("covered by tests/test_eda_e2e.py")
