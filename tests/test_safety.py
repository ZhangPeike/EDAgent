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


def test_new_file_removed_on_mid_apply_failure(tmp_path):
    (tmp_path / "a.yaml").write_text("one")

    def bad(staging):
        raise HwagentError("bad")

    with pytest.raises(HwagentError):
        apply_files(tmp_path, {"a.yaml": "two", "b.txt": "new"}, "t",
                    validator=bad)
    assert (tmp_path / "a.yaml").read_text() == "one"
    assert not (tmp_path / "b.txt").exists()


def test_new_file_removed_when_replace_fails_mid_loop(tmp_path):
    (tmp_path / "a.yaml").write_text("one")
    # A non-empty directory blocks os.replace(file, dir) after an earlier
    # new file has already landed.
    (tmp_path / "blocked").mkdir()
    (tmp_path / "blocked" / "keep.txt").write_text("x")
    with pytest.raises(OSError):
        apply_files(tmp_path, {"new.txt": "new", "blocked": "file"}, "t")
    assert (tmp_path / "a.yaml").read_text() == "one"
    assert not (tmp_path / "new.txt").exists()
    assert (tmp_path / "blocked" / "keep.txt").read_text() == "x"


def test_restore_rejects_path_traversal(tmp_path):
    (tmp_path / "a.yaml").write_text("one")
    ck = checkpoint(tmp_path, "t")
    import json
    m = json.loads((ck / "manifest.json").read_text())
    m["files"]["../evil.txt"] = "0" * 64
    (ck / "manifest.json").write_text(json.dumps(m))
    with pytest.raises(HwagentError):
        restore(tmp_path, ck)
