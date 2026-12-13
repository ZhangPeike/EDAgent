from hwagent.tools import calc


def test_555_period():
    assert abs(calc.astable_period(100_000, 1_500_000, 1e-6) - 2.1488) < 0.01


def test_555_duty():
    assert abs(calc.astable_duty(100_000, 1_500_000) - 0.5161) < 0.001


def test_charger_current():
    assert abs(calc.charger_current_a(2400) - 0.5) < 1e-9


def test_led_current():
    assert abs(calc.led_current_a(4.2, 1.9, 150) * 1000 - 15.333) < 0.05


def test_derating():
    assert calc.derating_ok(1500, 1000, 0.3)
    assert not calc.derating_ok(1000, 1000, 0.3)


def test_period_ok():
    assert calc.period_ok(2.149, 2.15, 0.10)
    assert not calc.period_ok(21.0, 2.15, 0.10)
