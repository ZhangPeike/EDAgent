import json

import pytest

from hwagent.errors import HwagentError
from hwagent.safety import apply_files, checkpoint, restore


def test_checkpoint_copies_files(tmp_path):
    (tmp_path / "a.yaml").write_text("one")
    ck = checkpoint(tmp_path, "t1")
    assert (ck / "a.yaml").read_text() == "one"
    assert (ck / "manifest.json").exists()


def test_apply_files_writes_atomically(tmp_path):
    (tmp_path / "a.yaml").write_text("one")
    apply_files(tmp_path, {"a.yaml": "two", "b.txt": "new"}, "t")
    assert (tmp_path / "a.yaml").read_text() == "two"
    assert (tmp_path / "b.txt").read_text() == "new"
    assert len(list((tmp_path / "checkpoints").iterdir())) == 1


def test_validator_failure_rolls_back(tmp_path):
    (tmp_path / "a.yaml").write_text("one")

    def bad(staging):
        raise HwagentError("bad")

    with pytest.raises(HwagentError):
        apply_files(tmp_path, {"a.yaml": "two"}, "t", validator=bad)
    assert (tmp_path / "a.yaml").read_text() == "one"


def test_restore_brings_back_checkpoint(tmp_path):
    (tmp_path / "a.yaml").write_text("one")
    ck = checkpoint(tmp_path, "before")
    (tmp_path / "a.yaml").write_text("two")
    restore(tmp_path, ck)
    assert (tmp_path / "a.yaml").read_text() == "one"


def test_restore_rejects_tampered_manifest(tmp_path):
    (tmp_path / "a.yaml").write_text("one")
    ck = checkpoint(tmp_path, "before")
    (ck / "a.yaml").write_text("tampered")
    with pytest.raises(HwagentError):
        restore(tmp_path, ck)
