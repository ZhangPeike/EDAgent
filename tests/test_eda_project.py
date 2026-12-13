import os
import shutil
from pathlib import Path

import pytest

from hwagent.eda.project import EdaError, scaffold


class FakeAdapter:
    def __init__(self, projects_root: Path, slug: str):
        self.projects_root = projects_root
        self.slug = slug
        self.available = True
        self.sessions = []

    def open_bare(self):
        self.sessions.append("bare")
        return "bare"

    def open(self, path):
        self.sessions.append(str(path))
        return "copy"

    def close(self, session):
        pass

    def invoke(self, session, js, timeout_ms=120000):
        if "createProject" in js:
            folder = self.projects_root / self.slug
            (folder / "sch" / "Schematic1").mkdir(parents=True)
            (folder / "pcb").mkdir()
            (folder / f"{self.slug}.eprj3").write_text("{}")
            return {"uuid": "p1", "name": self.slug,
                    "paths": [str(self.projects_root)],
                    "schs": [{"name": "Schematic1", "uuid": "s1",
                              "page": [{"name": "P1", "uuid": "pg1"}]}],
                    "pcbs": [{"name": "PCB1", "uuid": "pcb1"}]}
        if "deleteProject" in js:
            shutil.rmtree(self.projects_root / self.slug, ignore_errors=True)
            return True
        return {"schs": [{"name": "Schematic1", "uuid": "s1",
                          "page": [{"name": "P1", "uuid": "pg1"}]}],
                "pcbs": [{"name": "PCB1", "uuid": "pcb1"}]}


def test_scaffold_copies_and_reuses_docs(tmp_path):
    root = tmp_path / "projroot"
    root.mkdir()
    adapter = FakeAdapter(root, "hwagent-test-abcd1234")
    eda = scaffold(adapter, tmp_path / "workspace", "test")
    assert eda.folder == tmp_path / "workspace" / "project.eprj3"
    assert eda.file.exists()
    assert eda.schematic["name"] == "Schematic1"
    assert eda.pcb["name"] == "PCB1"
    assert eda.doc_counts == {"schematics": 1, "pcbs": 1}
    assert not (root / "hwagent-test-abcd1234").exists()  # original cleaned
    eda.close(adapter)


def test_scaffold_refuses_existing_target(tmp_path):
    root = tmp_path / "projroot"
    root.mkdir()
    (tmp_path / "workspace" / "project.eprj3").mkdir(parents=True)
    adapter = FakeAdapter(root, "hwagent-test-abcd1234")
    with pytest.raises(EdaError):
        scaffold(adapter, tmp_path / "workspace", "test")


skip_live = (shutil.which("lceda-pro") is None
             or os.environ.get("HWAGENT_EDA") == "0")


@pytest.mark.skipif(skip_live, reason="嘉立创EDA CLI 未安装或被 HWAGENT_EDA=0 禁用")
def test_scaffold_live(tmp_path):
    from hwagent.eda.lceda import LcedaAdapter
    adapter = LcedaAdapter()
    eda = None
    try:
        eda = scaffold(adapter, tmp_path, "hwagent-live")
        assert eda.file.exists()
        assert eda.schematic["page"]["name"] == "P1"
        assert eda.doc_counts == {"schematics": 1, "pcbs": 1}
    finally:
        if eda is not None:
            eda.close(adapter)
