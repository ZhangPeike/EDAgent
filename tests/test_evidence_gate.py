from conftest import FIX, KB
from hwagent.knowledge import loader


def test_inferred_rule_is_not_executable():
    doc = loader.load_file(FIX / "knowledge/inferred_executable.yaml")
    loader.validate_doc(doc, "rule")  # schema-valid
    assert loader.is_executable(doc, "rule") is False


def test_proposed_templates_not_executable():
    for name in ("templates/arm_min_system.yaml", "templates/fpga_min_system.yaml"):
        doc = loader.load_file(KB / name)
        kind = loader.detect_kind(doc)
        assert loader.is_executable(doc, kind) is False


def test_verified_artifacts_executable():
    doc = loader.load_file(KB / "boards/555_breathing_led.yaml")
    assert loader.is_executable(doc, "board-record") is True
