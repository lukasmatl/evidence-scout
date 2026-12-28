from concurrent.futures import ThreadPoolExecutor

import pytest

from scout_core.storage import components, storage_path


@pytest.mark.parametrize(
    "tool", ["code-scout", "review-scout", "factory", "scout-runner"]
)
def test_defaults(tmp_path, monkeypatch, tool):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path.parent)
    workspace = tmp_path / "a" / "repo"
    workspace.mkdir(parents=True)
    assert (
        storage_path(tool, workspace=workspace) == workspace / ".evidence-scout" / tool
    )
    assert storage_path(tool) == tmp_path / ".evidence-scout" / tool
    private = storage_path(tool, private_workspace=workspace)
    assert private != storage_path(tool, private_workspace=tmp_path / "b" / "repo")
    assert private == storage_path(tool, private_workspace=workspace / ".." / "repo")
    assert not private.parents[1].exists()
    assert not (workspace / ".evidence-scout").exists()

    def write(_):
        return storage_path(tool, private_workspace=workspace, create=True)

    with ThreadPoolExecutor(4) as pool:
        assert set(pool.map(write, range(16))) == {private}
    assert private.stat().st_mode & 0o777 == 0o700


def test_invalid(tmp_path):
    with pytest.raises(ValueError):
        components("unknown")
    for child in ("..", "/abs", "a/../b", ""):
        with pytest.raises(ValueError):
            components("factory", child)
    (tmp_path / ".evidence-scout").symlink_to(tmp_path.parent)
    for create in (False, True):
        with pytest.raises((ValueError, OSError)):
            storage_path("factory", workspace=tmp_path, create=create)


@pytest.mark.parametrize(
    "tool,old", [("factory", ".factory"), ("code-scout", ".code-scout")]
)
def test_transition(tmp_path, tool, old):
    legacy = tmp_path / old
    canonical = storage_path(tool, workspace=tmp_path)
    legacy.mkdir()
    (legacy / "intent.json").write_text("original")
    assert storage_path(tool, "missing", workspace=tmp_path) == legacy / "missing"
    assert not (legacy / "missing").exists()
    with pytest.raises(ValueError, match="migrate"):
        storage_path(tool, workspace=tmp_path, create=True)
    assert not canonical.exists()
    canonical.mkdir(parents=True)
    for create in (True, False):
        with pytest.raises(ValueError) as error:
            storage_path(tool, workspace=tmp_path, create=create)
        assert all(str(path) in str(error.value) for path in (canonical, legacy))
    (legacy / "intent.json").rename(canonical / "intent.json")
    marker = legacy / "skills.lock.json"
    marker.touch()
    with pytest.raises(ValueError):
        storage_path(tool, workspace=tmp_path)
    marker.unlink()
    if tool == "factory":
        assert storage_path(tool, workspace=tmp_path) == canonical
    legacy.rmdir()
    assert (
        storage_path(tool, workspace=tmp_path, create=True) / "intent.json"
    ).read_text() == "original"


def test_runner_partition(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    repo = tmp_path / "a"
    target = storage_path("scout-runner", private_workspace=repo)
    old = tmp_path / ".local/state/scout-runner" / target.name
    old.mkdir(parents=True)
    assert storage_path("scout-runner", private_workspace=repo) == old
    assert storage_path("scout-runner", private_workspace=tmp_path / "b") != old
    assert not target.exists()


def test_index_and_config_share_migration(tmp_path):
    from code_scout.storage.schema import database_path, open_storage
    from code_scout.workspace.config import create_workspace_config

    old = tmp_path / ".code-scout"
    old.mkdir()
    (old / "config.yaml").touch()
    assert database_path(tmp_path) == old / "code-scout.db"
    with pytest.raises(ValueError, match="migrate"):
        open_storage(tmp_path)
    with pytest.raises(ValueError, match="migrate"):
        create_workspace_config(tmp_path, force=True)
    assert list(old.iterdir()) == [old / "config.yaml"]
    target = tmp_path / ".evidence-scout/code-scout"
    assert not target.exists()
    target.parent.mkdir()
    old.rename(target)
    assert create_workspace_config(tmp_path, force=True).read_text()
    assert not database_path(tmp_path).exists()
    assert database_path(tmp_path).parent == target


def test_unrelated_factory_and_home_override(tmp_path, monkeypatch):
    from scout_core.config import global_config_path

    monkeypatch.setenv("HOME", str(tmp_path))
    old = tmp_path / ".factory"
    old.mkdir()
    (old / "other").touch()
    assert storage_path("factory", workspace=tmp_path, create=True).name == "factory"
    (old / "skills.lock.json").touch()
    with pytest.raises(ValueError, match="migrate"):
        storage_path("factory", workspace=tmp_path)
    (tmp_path / ".code-scout").mkdir()
    assert global_config_path({}) == tmp_path / ".code-scout/config.toml"
    with pytest.raises(ValueError, match="migrate"):
        global_config_path({}, create=True)
    assert (
        global_config_path({"CODE_SCOUT_HOME": str(old)}, create=True)
        == old / "config.toml"
    )
