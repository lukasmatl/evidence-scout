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


def test_workspace_runs(tmp_path, monkeypatch):
    from uuid import UUID

    from scout_core.storage import run_directory
    from scout_runner.storage import report

    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.chdir(tmp_path)
    for workspace in (tmp_path / "one", tmp_path / "two"):
        workspace.mkdir()
        for number in (1, 2):
            run_id = UUID(int=number)
            expected = workspace / ".evidence-scout/scout-runner/runs" / str(run_id)
            assert run_directory(workspace, run_id) == expected
            assert not expected.exists()
            assert (
                report.run_directory(str(run_id), workspace=workspace, create=True)
                == expected
            )
            assert expected.stat().st_mode & 0o777 == 0o700
    assert report.run_directory(
        run_id, create=False
    ) == tmp_path / expected.relative_to(workspace)
    assert not (tmp_path / "home").exists()


@pytest.mark.parametrize("create", [False, True])
def test_run_boundaries(tmp_path, monkeypatch, create):
    from uuid import UUID

    from scout_core.storage import run_directory

    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    for name in ("bad", "../outside", str(tmp_path), "a" * 32):
        with pytest.raises(ValueError):
            run_directory(workspace, name, create=create)
    assert not list(workspace.iterdir())
    outside = tmp_path / "outside"
    outside.mkdir()
    run_id = UUID(int=1)
    directory = workspace
    for part in (".evidence-scout", "scout-runner", "runs", str(run_id)):
        directory /= part
        directory.symlink_to(outside)
        with pytest.raises((ValueError, OSError)):
            run_directory(workspace, run_id, create=create)
        assert not list(outside.iterdir())
        directory.unlink()
        directory.mkdir()


@pytest.mark.parametrize(
    ("tool", "defaults", "key", "personal", "project", "cli"),
    [
        (
            "code-scout",
            {"profile": "", "engines": {"fast": {"max_turns": 8}}},
            "profile",
            "fast",
            "sub",
            "reasoning",
        ),
        (
            "scout-runner",
            dict(timeout_seconds=1200, iterations=4, agent="", model="", variant=""),
            "iterations",
            9,
            3,
            1,
        ),
    ],
)
@pytest.mark.parametrize("selected", [False, True])
def test_workspace_preferences(
    tmp_path, monkeypatch, tool, defaults, key, personal, project, cli, selected
):
    from scout_core.config import ConfigError, resolve_config

    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    directory = home / ".evidence-scout" / tool
    env = {}
    if selected:
        directory = tmp_path / "selected"
        env[tool.upper().replace("-", "_") + "_HOME"] = str(directory)
    directory.mkdir(parents=True)
    global_file = directory / "config.toml"
    content = f"{key} = {personal!r}\n"
    global_file.write_text(content)
    workspace = tmp_path / "project"
    local = workspace / ".evidence-scout" / tool / "config.toml"
    local.parent.mkdir(parents=True)
    sibling = tmp_path / "other"
    sibling.mkdir()

    def resolve(root, **flags):
        return resolve_config(
            tool, defaults, workspace=root, environment=env, flags=flags
        )

    assert resolve(workspace).values[key] == personal
    local.write_text(f"{key} = {project!r}")
    settings = resolve(workspace)
    assert settings.values == {**defaults, key: project}
    assert settings.provenance[key] == str(local)
    override = resolve(workspace, **{key: cli})
    assert override.values[key] == cli
    assert override.provenance[key] == "CLI"
    assert resolve(sibling).values == {**defaults, key: personal}
    for invalid in ("[", f"{key} = true", 'runs = "generated"'):
        local.write_text(invalid)
        with pytest.raises(ConfigError, match="config.toml"):
            resolve(workspace)
    assert global_file.read_text() == content
    assert list(directory.iterdir()) == [global_file]


def test_preloaded_code_scout_defaults(tmp_path, monkeypatch):
    from scout_core.config import ConfigError, resolve_config

    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    workspace = tmp_path / "repo"
    local = workspace / ".evidence-scout/code-scout/config.toml"
    local.parent.mkdir(parents=True)
    defaults = {"profile": "fast", "engines": {"fast": {"max_turns": 8}}}

    def resolve(**flags):
        return resolve_config(
            "code-scout",
            defaults,
            workspace=workspace,
            environment={},
            global_loaded=True,
            flags=flags,
        )

    local.write_text("engines.fast.max_turns = 12")
    assert resolve().values == {
        "profile": "fast",
        "engines": {"fast": {"max_turns": 12}},
    }
    assert (
        resolve(engines={"fast": {"max_turns": 6}}).values["engines"]["fast"][
            "max_turns"
        ]
        == 6
    )
    local.write_text("engines.fast.max_turns = 101")
    with pytest.raises(ConfigError, match="max_turns"):
        resolve()
