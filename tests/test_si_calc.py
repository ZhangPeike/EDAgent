"""Deterministic SI calculator golden values.

Sources:
- IPC-2141A microstrip/stripline formulas: Analog Devices MT-094 Eq.3/Eq.7
- Propagation delay / critical length: MT-094
"""
import pytest

from hwagent.tools import calc


def test_microstrip_z0_mt094_example():
    # MT-094: 2-layer, W=20mil, 1oz (T=1.4mil), H=10mil, FR-4 er=4 -> ~50 ohm
    z = calc.microstrip_z0(4.0, 10.0, 20.0, 1.4)
    assert z == pytest.approx(50.0, abs=5.0)


def test_microstrip_z0_planned_geometry():
    # Plan golden: er=4.2, H=7.87mil, W=14.57mil, T=1.4mil -> ~47.1 ohm
    assert calc.microstrip_z0(4.2, 7.87, 14.57, 1.4) == pytest.approx(47.1, abs=0.2)
    # Ignoring copper thickness raises it (~51.3 ohm)
    assert calc.microstrip_z0(4.2, 7.87, 14.57, 0.0) == pytest.approx(51.3, abs=0.2)


def test_microstrip_z0_wh2_is_50ohm():
    # MT-094 rule of thumb: er=4, W/H=2 -> ~50 ohm (H=10mil -> W=20mil)
    z = calc.microstrip_z0(4.0, 10.0, 20.0, 0.0)
    assert z == pytest.approx(50.0, abs=5.0)


def test_stripline_z0_formula():
    # Symmetric stripline, er=4, B=20mil, W=10mil, T=1.4mil
    z = calc.stripline_z0(4.0, 20.0, 10.0, 1.4)
    assert 35.0 < z < 50.0


def test_prop_delay_microstrip():
    # ~136 ps/in = ~5.36 ps/mm for er=4 microstrip (w/h=2)
    d = calc.prop_delay_ps_per_mm(4.0, "microstrip", 2.0, 1.0)
    assert d == pytest.approx(5.36, abs=0.6)


def test_prop_delay_stripline():
    # ~170 ps/in = ~6.69 ps/mm for er=4 stripline
    d = calc.prop_delay_ps_per_mm(4.0, "stripline")
    assert d == pytest.approx(6.69, abs=0.1)


def test_skew_length_conversion():
    # 1 ps of skew ~ 0.15 mm in stripline er=4
    assert calc.skew_mm_from_ps(1.0, 4.0, "stripline") == pytest.approx(0.15, abs=0.01)


def test_fmax_from_rise_time():
    # tr = 0.35/fmax  ->  fmax = 0.35/tr ; 3500 ps -> 100 MHz
    assert calc.fmax_from_tr_ps(3500.0) == pytest.approx(100e6, rel=1e-6)


def test_needs_termination_boundary():
    # er=4 microstrip: 300mm delay ~1752ps >= 1750ps (tr/2) -> terminate
    assert calc.needs_termination(300.0, 3500.0, 4.0, "microstrip", 2.0, 1.0) is True
    # 100mm delay ~584ps < 1750ps -> no termination
    assert calc.needs_termination(100.0, 3500.0, 4.0, "microstrip", 2.0, 1.0) is False


def test_source_series_r():
    assert calc.source_series_r(50.0, 10.0) == 40.0
