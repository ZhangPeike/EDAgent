from conftest import FIX, RULES
from hwagent.board import load_board
from hwagent.knowledge.interface_check import check_path


def _run(rel):
    return check_path(load_board(FIX / rel), [str(RULES)])


def _ids(res):
    return {f["rule_id"] for f in res["findings"]}


def test_555_passes():
    res = _run("boards/555_breathing_led.board.yaml")
    assert res["summary"]["pass"] is True
    assert res["findings"] == []


def test_ch340n_passes():
    res = _run("boards/ch340n_usb_uart.board.yaml")
    assert res["summary"]["pass"] is True


def test_adis_conflict_with_alternatives():
    res = _run("boards/adis16470_spi.board.yaml")
    ids = _ids(res)
    assert "SPI-001" in ids and "SPI-005" in ids
    spi5 = next(f for f in res["findings"] if f["rule_id"] == "SPI-005")
    assert spi5["alternatives"]


def test_injected_negatives_emit_expected_rules():
    cases = {
        "boards/injected/555_missing_decoupling.board.yaml": "DEC-",
        "boards/injected/ch340n_level_conflict.board.yaml": "LVL-001",
        "boards/injected/ch340n_uart_no_cross.board.yaml": "BUS-001",
        "boards/injected/power_over_derating.board.yaml": "PWR-002",
    }
    for rel, expected in cases.items():
        ids = _ids(_run(rel))
        if expected.endswith("-"):
            assert any(x.startswith(expected) for x in ids), (rel, ids)
        else:
            assert expected in ids, (rel, ids)
