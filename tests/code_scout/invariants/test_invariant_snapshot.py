import pytest

from code_scout.invariant.snapshot import load_snapshot
from code_scout.pipeline.scan import scan_workspace
from code_scout.storage import open_storage
from code_scout.workspace.config import create_workspace_config


@pytest.fixture
def pinned(tmp_path):
    create_workspace_config(tmp_path)
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.py").write_text("raise RuntimeError('never run')\n")
    (src / "b.py").write_text("pass")
    (tmp_path / "other.py").write_text("invalid !")
    return scan_workspace(str(tmp_path), extractor="package_metadata").snapshot_id


def test_replay(tmp_path, pinned):
    (tmp_path / "src/a.py").unlink()
    (tmp_path / "src/b.py").write_text("!")
    result = load_snapshot(str(tmp_path), pinned, ("src",))
    assert result.complete
    assert list(result.analyzed) == ["src/a.py", "src/b.py"]
    assert result.analyzed["src/b.py"][1].body[0].__class__.__name__ == "Pass"
    full = load_snapshot(str(tmp_path), pinned)
    assert full.unparseable == ("other.py",)
    assert not full.complete


@pytest.mark.parametrize(
    "scope", ["../src", "/src", "src/../src", "C:/src", "", "src/a.py"]
)
def test_scope(tmp_path, pinned, scope):
    with pytest.raises(ValueError):
        load_snapshot(str(tmp_path), pinned, (scope,))


def test_unavailable(tmp_path, pinned):
    with open_storage(tmp_path) as db:
        db.execute("DROP TRIGGER prevent_source_revision_deletion")
        db.execute("DELETE FROM source_revisions WHERE path='src/b.py'")
    result = load_snapshot(str(tmp_path), pinned, ("src",))
    assert result.unavailable == ("src/b.py",)
    assert not result.complete


def test_corrupt(tmp_path, pinned):
    with open_storage(tmp_path) as db:
        db.execute("DROP TRIGGER prevent_source_blob_mutation")
        db.execute("UPDATE source_blobs SET bytes=zeroblob(size_bytes)")
    with pytest.raises(ValueError, match="integrity"):
        load_snapshot(str(tmp_path), pinned)


def test_incomplete_manifest(tmp_path, monkeypatch):
    from code_scout.pipeline import scan

    create_workspace_config(tmp_path)
    (tmp_path / "empty.py").write_text("")
    monkeypatch.setattr(scan, "capture_sources_before_harvest", lambda *a, **kw: ())
    snapshot = scan_workspace(str(tmp_path), extractor="package_metadata")
    assert not load_snapshot(str(tmp_path), snapshot.snapshot_id).manifest_complete
