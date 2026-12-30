from concurrent.futures import ThreadPoolExecutor

import pytest

from scout_core.storage import ROOT, initialize_workspace_directory, storage_path


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    yield
    assert not home.exists()


@pytest.mark.parametrize(
    "tool", ["factory", "code-scout", "review-scout", "scout-runner"]
)
@pytest.mark.parametrize("parent_exists", [True, False])
def test_initialize(tmp_path, tool, parent_exists):
    parent = tmp_path / ROOT
    if parent_exists:
        parent.mkdir()
    target = parent / tool
    assert storage_path(tool, workspace=tmp_path) == target
    assert parent.exists() == parent_exists
    with ThreadPoolExecutor(max_workers=4) as pool:
        calls = [
            pool.submit(initialize_workspace_directory, tool, tmp_path)
            for _ in range(8)
        ]
        assert all(call.result() == target for call in calls)
    assert list(parent.iterdir()) == [target]
    assert not list(target.iterdir())
    sentinel = target / "keep"
    sentinel.write_text("original")
    assert initialize_workspace_directory(tool, tmp_path) == target
    assert sentinel.read_text() == "original"


def test_invalid(tmp_path):
    file = tmp_path / "file"
    file.touch()
    for root in (file, tmp_path / "missing"):
        with pytest.raises(ValueError, match="workspace"):
            initialize_workspace_directory("factory", root)
    with pytest.raises(ValueError, match="Unknown"):
        initialize_workspace_directory("../other", tmp_path)
    assert list(tmp_path.iterdir()) == [file]


@pytest.mark.parametrize(
    "tool,name", [("factory", "intent.json"), ("code-scout", "config.yaml")]
)
def test_legacy(tmp_path, tool, name):
    legacy = tmp_path / f".{tool}"
    legacy.mkdir()
    (legacy / name).write_text("original")
    assert initialize_workspace_directory(tool, tmp_path) == legacy
    assert not (tmp_path / ROOT).exists()
    with pytest.raises(ValueError, match="migrate"):
        storage_path(tool, workspace=tmp_path, create=True)
    (tmp_path / ROOT / tool).mkdir(parents=True)
    with pytest.raises(ValueError, match="migrate"):
        initialize_workspace_directory(tool, tmp_path)
    assert (legacy / name).read_text() == "original"


@pytest.mark.parametrize("component", [ROOT, f"{ROOT}/factory", ".factory"])
@pytest.mark.parametrize("link", [True, False])
def test_unsafe(tmp_path, component, link):
    outside = tmp_path / "outside"
    outside.mkdir()
    path = tmp_path / component
    path.parent.mkdir(exist_ok=True)
    if link:
        path.symlink_to(outside)
    else:
        path.touch()
    with pytest.raises(ValueError):
        initialize_workspace_directory("factory", tmp_path)
    assert not list(outside.iterdir())


def test_status_dispatch(tmp_path, monkeypatch, capsys):
    from code_scout.commands.cli import RootFallbackApp

    monkeypatch.chdir(tmp_path)
    root = tmp_path / "project"
    root.mkdir()
    target = root / ROOT / "code-scout"
    args = ["status", "--workspace", str(root), "--format", "json"]
    runner = RootFallbackApp()
    runner(["status", "--help"])
    capsys.readouterr()
    assert not target.parent.exists()
    for _ in range(2):
        result = runner(args)
        assert list(target.parent.iterdir()) == [target]
        assert result == 0, capsys.readouterr().out
        assert "missing" in capsys.readouterr().out
        target.rmdir()
    target.mkdir()
    keep = target / "keep"
    keep.write_text("original")
    runner(args)
    assert keep.read_text() == "original"
    keep.unlink()
    target.rmdir()
    target.touch()
    result = runner(args)
    assert result == 1
    diagnostic = capsys.readouterr()
    assert str(target) in diagnostic.err + diagnostic.out
    assert "Traceback" not in diagnostic.err
    assert not (tmp_path / ROOT).exists()


def test_query_dispatch(tmp_path, monkeypatch):
    from code_scout.commands.cli import execute_scout
    from code_scout.core.errors import CodeScoutError

    monkeypatch.chdir(tmp_path)
    root = tmp_path / "project"
    root.mkdir()

    class Stub:
        def execute(self, request):
            assert (root / ROOT / "code-scout").is_dir()
            raise CodeScoutError("model boundary")

    with pytest.raises(CodeScoutError, match="model boundary"):
        execute_scout(["-q", "where?", "--workspace", str(root)], registry=Stub())


def test_factory_dispatch(tmp_path, monkeypatch, capsys):
    from ai_factory.commands.cli import main

    monkeypatch.chdir(tmp_path)
    workspace = tmp_path / "project"
    workspace.mkdir()
    parent = workspace / ROOT
    folder = parent / "factory"
    options = ["--workspace", str(workspace), "--json"]
    install = ["equip", "install", "--scope", "project", "--pack", "factory", *options]
    status = ["equip", "status", *options]
    assert main([*install, "--dry-run"]) == 0
    assert main([*status, "--invalid"]) == 64
    assert main(["equip", "catalog"]) == 0
    assert not parent.exists()
    for _ in range(2):
        code = main(status)
        assert list(parent.iterdir()) == [folder]
        folder.rmdir()
        assert code != 0
    folder.write_text("keep")
    capsys.readouterr()
    assert main(status) == 2
    output = capsys.readouterr()
    assert "factory-storage" in output.out
    assert not output.err
    assert folder.read_text() == "keep"
    folder.unlink()
    assert main(install) == 0
    sentinel = folder / "keep"
    sentinel.write_text("original")
    assert main(install) == 0
    assert sentinel.read_text() == "original"
    assert list(parent.iterdir()) == [folder]
    assert not (tmp_path / ROOT).exists()


def test_review_dispatch(tmp_path, monkeypatch, capsys):
    import subprocess

    from review_scout.commands.cli import main

    root = tmp_path / "repo"
    root.mkdir()
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    workspace = ["--workspace", str(root)]
    parent = root / ROOT
    target = parent / "review-scout"
    show = ["show", "a" * 64, *workspace]
    assert main(["plan", *workspace]) == 2
    assert main(["show", "a" * 64, "--workspace", str(root / "missing")]) == 2
    assert not parent.exists()
    capsys.readouterr()
    assert main(show) == 2
    assert capsys.readouterr().err.strip() == "Invalid or unavailable report"
    assert list(parent.iterdir()) == [target]
    target.rmdir()
    assert main(["plan", "--staged", *workspace]) in (0, 1)
    assert list(parent.iterdir()) == [target]
    target.rmdir()
    target.write_text("keep")
    capsys.readouterr()
    assert main(show) == 2
    error = capsys.readouterr().err
    assert "Cannot initialize review-scout" in error and "Traceback" not in error
    assert target.read_text() == "keep"
    target.unlink()
    for command in (
        ["review", "--staged"],
        ["context", "--staged", "--bundle", "0" * 64],
    ):
        main([*command, *workspace])
        assert target.is_dir()
        marker = target / "keep"
        marker.write_text("existing")
        assert main(show) == 2
        assert marker.read_text() == "existing"
        marker.unlink()
        target.rmdir()
    assert not (tmp_path / ROOT).exists()


def test_runner_plan(tmp_path, monkeypatch):
    from scout_runner.commands.cli import main

    cwd = tmp_path / "work"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    prd = tmp_path / "prd.json"
    prd.write_text(
        '{"name":"demo","userStories":[{"id":"A","title":"A",'
        '"description":"test","priority":1,"passes":false,'
        '"acceptanceCriteria":["ok"]}]}'
    )
    target = cwd / ROOT / "scout-runner"
    assert main(["validate", str(prd)]) == 0
    assert not target.parent.exists()
    for _ in range(2):
        assert main(["plan", str(prd)]) == 0
        target.rmdir()
    assert not (tmp_path / ROOT).exists()
    target.touch()
    with pytest.raises(SystemExit) as error:
        main(["plan", str(prd)])
    assert error.value.code == 2
    assert target.is_file()


def test_runner_read(tmp_path, monkeypatch):
    from scout_runner.commands import cli

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("scout_runner.storage.journal.query", lambda *a, **kw: {})
    assert cli.main(["status", "00000000-0000-0000-0000-000000000001"]) == 0
    assert (tmp_path / ROOT / "scout-runner").is_dir()


def test_runner_resume(tmp_path, monkeypatch):
    from unittest.mock import Mock

    from scout_runner.execution import reconcile

    recorded = tmp_path / "recorded"
    recorded.mkdir()
    journal = Mock()
    journal.snapshot.return_value = dict(
        runs=[
            dict(
                workspace=str(recorded),
                cancel_requested=False,
                status="delivered",
                final_receipt="{}",
            )
        ],
        events=[],
        turns=[],
    )
    monkeypatch.setattr(
        reconcile,
        "checked_inputs",
        lambda *a: (None, None, None, [], {"completion_receipt": {}}, None),
    )
    for preview in (True, False):
        assert reconcile.recover(tmp_path, journal, {}, preview) == 0
        assert (recorded / ROOT / "scout-runner").exists() != preview
    assert not (tmp_path / ROOT).exists()


def test_runner_batch(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from scout_runner.commands import cli
    from scout_runner.storage import journal

    roots = [tmp_path / name for name in ("one", "two")]
    for root in roots:
        root.mkdir()
    policy = SimpleNamespace(workers=1, max_turns=1)
    queues = [
        (root, SimpleNamespace(stories=[]), "config", policy, "prd") for root in roots
    ]
    monkeypatch.setattr(cli, "new_run", lambda *args: None)

    def stop_before_execution(*args, **kwargs):
        assert all((root / ROOT / "scout-runner").is_dir() for root in roots)
        raise RuntimeError("execution stub")

    monkeypatch.setattr(journal, "schedule", stop_before_execution)
    with pytest.raises(RuntimeError, match="execution stub"):
        cli.dispatch(queues, 2)


@pytest.mark.parametrize("reverse", [False, True])
def test_workspace_coexistence(tmp_path, monkeypatch, capsys, reverse):
    import subprocess

    from ai_factory.commands.cli import main as factory
    from code_scout.commands.cli import RootFallbackApp
    from review_scout.commands.cli import main as review
    from scout_runner.commands.cli import main as runner

    tmp_path = tmp_path / "repo"
    tmp_path.mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("builtins.input", lambda *_: pytest.fail("unexpected prompt"))

    def git(*args):
        return subprocess.check_output(["git", *args])

    git("init", "-q")
    tracked = tmp_path / "tracked.txt"
    tracked.write_text("original")
    git("add", tracked.name)
    workspace = ["--workspace", str(tmp_path)]
    code = RootFallbackApp()
    def missing_journal(*args, **kwargs):
        assert not any((parent / "scout-runner").iterdir())
        raise FileNotFoundError("missing journal")

    monkeypatch.setattr("scout_runner.storage.journal.query", missing_journal)
    reads = [
        ("code-scout", code, ["status", *workspace, "--format", "json"], 0),
        ("factory", factory, ["equip", "status", *workspace, "--json"], 2),
        ("review-scout", review, ["show", "a" * 64, *workspace], 2),
        ("scout-runner", runner, ["status", "00000000-0000-0000-0000-000000000001"], 2),
    ]
    parent = tmp_path / ROOT
    for _, dispatch, args, _ in reads:
        try:
            dispatch([*args[:1], "--help"])
        except SystemExit as exc:
            assert exc.code == 0
        assert not parent.exists()
    capsys.readouterr()
    expected = set()
    for name, dispatch, args, result in reversed(reads) if reverse else reads:
        if dispatch is runner:
            with pytest.raises(SystemExit) as error:
                runner(args)
            assert error.value.code == result
        else:
            assert dispatch(args) == result
        output = capsys.readouterr()
        if name == "scout-runner":
            assert "missing journal" in output.err
        if name == "code-scout":
            assert "missing" in output.out
        expected.add(parent / name)
        assert set(parent.iterdir()) == expected
        assert all(folder.is_dir() and not any(folder.iterdir()) for folder in expected)
    assert git("ls-files") == b"tracked.txt\n"
    assert not git("diff")
    assert tracked.read_text() == "original"
