from conftest import FIX, KB
from hwagent.knowledge import loader


def test_all_knowledge_artifacts_valid():
    results = loader.validate_paths([str(KB)])
    assert results, "expected at least one artifact"
    bad = [r for r in results if not r["valid"]]
    assert not bad, bad


def test_knowledge_artifacts_present():
    results = loader.validate_paths([str(KB / "boards"), str(KB / "circuits"),
                                     str(KB / "components"), str(KB / "templates")])
    # 2 boards/circuits + 2 prior components(adis, fmuv6x) + 2 templates
    # + 3 ESS MCU/equivalence + 3 E2/E3 MCU facts (esp32, esp32c3, stm32h753) = 12
    assert len(results) == 12
    assert all(r["valid"] for r in results)


def test_missing_provenance_rejected():
    results = loader.validate_paths([str(FIX / "knowledge/missing_provenance.yaml")])
    assert len(results) == 1
    assert results[0]["valid"] is False
