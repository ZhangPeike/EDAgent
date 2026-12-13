import pytest

from hwagent.errors import SchemaError, UnsupportedRequest
from hwagent.planner.rules_fallback import plan
from hwagent.planner.schema import validate_requirements


def test_555_prompt_extracts_constraints():
    doc = plan("设计一个5V USB供电的555 LED呼吸灯，成本不超过10元，板子不大于30x20mm")
    validate_requirements(doc)
    assert doc["design"]["circuit"] == "ne555_blinker_v1"
    assert doc["spec"]["dimensions"]["max_mm"] == [30, 20]
    assert doc["spec"]["cost"]["cny_max"] == 10
    assert doc["spec"]["input"]["vin_nominal_v"] == 5.0
    assert doc["provenance"]["planner"] == "rules_fallback"


def test_555_period_parameter():
    doc = plan("555 呼吸灯，呼吸周期 3 秒，5V 供电")
    validate_requirements(doc)
    assert doc["design"]["params"]["period_s"] == 3.0


def test_ch340n_prompt_selected():
    doc = plan("USB Type-C转串口模块，用CH340N，带电源指示灯和TX/RX指示灯")
    validate_requirements(doc)
    assert doc["design"]["circuit"] == "ch340n_usb_uart_v1"
    assert {i["kind"] for i in doc["spec"]["interfaces"]} == {"usb", "uart"}


def test_defaults_recorded_as_assumptions():
    doc = plan("555 呼吸灯")
    texts = " ".join(a["text"] for a in doc["assumptions"])
    assert "30x20" in texts or "30×20" in texts
    assert "10" in texts


def test_unknown_prompt_rejected():
    with pytest.raises(UnsupportedRequest) as e:
        plan("设计一块 220V 交流电机驱动板")
    assert "ne555_blinker_v1" in str(e.value)
    assert "ch340n_usb_uart_v1" in str(e.value)


def test_schema_rejects_missing_field():
    with pytest.raises(SchemaError):
        validate_requirements({"kind": "spec", "spec": {}, "design": {"circuit": "ne555_blinker_v1"}})


def test_non_5v_prompt_rejected():
    with pytest.raises(UnsupportedRequest) as e:
        plan("设计一个12V供电的555呼吸灯")
    assert "5V USB" in str(e.value)


def test_battery_prompt_rejected():
    with pytest.raises(UnsupportedRequest):
        plan("3节AA电池供电的555呼吸灯")


def test_missing_supply_is_an_assumption():
    doc = plan("555 呼吸灯")
    texts = " ".join(a["text"] for a in doc["assumptions"])
    assert "未指定供电" in texts
