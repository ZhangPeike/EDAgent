import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures"
KB = ROOT / "hardware-knowledge"
RULES = KB / "interfaces"

for p in (str(ROOT), str(Path(__file__).resolve().parent)):
    if p not in sys.path:
        sys.path.insert(0, p)


@pytest.fixture(scope="session")
def rules():
    from hwagent.knowledge import loader

    return loader.load_rules([str(RULES)])
