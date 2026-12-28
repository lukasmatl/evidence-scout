import fcntl
import sqlite3
from pathlib import Path

import pytest

from scout_core.migration import migrate


def test_retry(tmp_path, monkeypatch):
    old = tmp_path / ".code-scout"
    old.mkdir()
    (old / "config.yaml").write_text("config")
    factory = tmp_path / ".factory"
    factory.mkdir()
    (factory / "intent.json").write_text("{}")
    (factory / "other").write_text("keep")
    shared = tmp_path / ".evidence-scout"
    assert len(migrate(tmp_path)) == 2
    assert not shared.exists()
    rename = Path.rename

    def interrupt(self, target):
        if target == shared / "factory":
            raise PermissionError(target)
        return rename(self, target)

    monkeypatch.setattr(Path, "rename", interrupt)
    with pytest.raises(PermissionError):
        migrate(tmp_path, apply=True)
    assert (old / "config.yaml").exists()
    assert not (shared / "code-scout").exists()
    monkeypatch.undo()
    migrate(tmp_path, apply=True)
    assert (shared / "factory/intent.json").read_text() == "{}"
    assert (factory / "other").read_text() == "keep"
    assert not migrate(tmp_path, apply=True)
    assert list(shared.glob(".migration-*/code-scout/config.yaml"))


def test_conflict(tmp_path):
    old = tmp_path / ".code-scout"
    old.mkdir()
    link = old / "verification"
    link.symlink_to(tmp_path)
    with pytest.raises(ValueError):
        migrate(tmp_path, apply=True)
    link.unlink()
    lock = old / "workspace.lock"
    lock.touch()
    (old / "verification").mkdir()
    lock = lock.rename(old / "verification/workspace.lock")
    with lock.open() as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        with pytest.raises(BlockingIOError):
            migrate(tmp_path, apply=True)
    (tmp_path / ".evidence-scout/code-scout").mkdir(parents=True)
    with pytest.raises(FileExistsError):
        migrate(tmp_path, apply=True)
    assert lock.exists()


def test_wal(tmp_path):
    old = tmp_path / ".code-scout"
    old.mkdir()
    db = sqlite3.connect(old / "code-scout.db")
    try:
        db.execute("pragma journal_mode=wal")
        db.execute("create table facts(id)")
        db.execute("insert into facts values (42)")
        db.commit()
        assert (old / "code-scout.db-wal").stat().st_size
        migrate(tmp_path, apply=True)
        with sqlite3.connect(
            tmp_path / ".evidence-scout/code-scout/code-scout.db"
        ) as snapshot:
            assert snapshot.execute("select * from facts").fetchall() == [(42,)]
    finally:
        db.close()


def test_busy_sqlite(tmp_path):
    import subprocess
    import sys

    old = tmp_path / ".code-scout"
    old.mkdir()
    with sqlite3.connect(old / "code-scout.db") as db:
        db.execute("pragma journal_mode=wal")
        db.execute("begin immediate")
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "scout_core.migration",
                "--workspace",
                str(tmp_path),
                "--apply",
            ],
            capture_output=True,
        )
        assert result.returncode == 2, result.stderr
        assert not (tmp_path / ".evidence-scout").exists()


def test_process_interruption(tmp_path):
    import subprocess
    import sys

    from code_scout.engines.dede import _workspace_graph_path

    old = tmp_path / ".code-scout"
    old.mkdir()
    (old / "dede-graph.json").write_text("{}")
    (old / "graphify-out").mkdir()
    (old / "graphify-out/graph.json").write_text("graph")
    factory = tmp_path / ".factory"
    factory.mkdir()
    (factory / "intent.json").write_text("intent")
    script = """
import os
import sys
from pathlib import Path
from scout_core.migration import migrate
rename = Path.rename
def crash(source, target):
    if target.name == 'factory' and source.parent.name == 'stage':
        os._exit(17)
    return rename(source, target)
Path.rename = crash
migrate(Path(sys.argv[1]), apply=True)
"""
    assert (
        subprocess.run([sys.executable, "-c", script, str(tmp_path)]).returncode == 17
    )
    command = [
        sys.executable,
        "-m",
        "scout_core.migration",
        "--workspace",
        str(tmp_path),
    ]
    assert "Interrupted" in subprocess.check_output(command, text=True)
    subprocess.run([*command, "--apply"], check=True)
    graph, reason = _workspace_graph_path(tmp_path, ".code-scout/dede-graph.json")
    assert graph is not None and graph.read_text() == "{}", reason
    assert (graph.parent / "graphify-out/graph.json").read_text() == "graph"
    assert (tmp_path / ".evidence-scout/factory/intent.json").read_text() == "intent"
    assert "Nothing to migrate" in subprocess.check_output(
        [*command, "--apply"], text=True
    )


def test_conflicting_profile(tmp_path, monkeypatch):
    from scout_core.migration import components, migrate

    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    old = home / ".code-scout"
    old.mkdir(parents=True, mode=0o700)
    source = old / "config.yaml"
    source.write_text("old")
    source.chmod(0o600)
    target = home.joinpath(*components("code-scout"), "config.yaml")
    target.parent.mkdir(parents=True, mode=0o700)
    target.write_text("new")
    for apply in (False, True):
        with pytest.raises(FileExistsError):
            migrate(tmp_path, apply=apply)
    assert source.read_text() == "old"
    assert target.read_text() == "new"


def test_partition_retry(tmp_path, monkeypatch):
    from scout_core.migration import components, migrate

    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    parts = components("scout-runner", private_workspace=tmp_path)
    old = home / ".local/state/scout-runner" / parts[2]
    old.mkdir(mode=0o700, parents=True)
    other = old.with_name("other")
    other.mkdir()
    (old / "writer.lock").touch(mode=0o600)
    old.rename(old.with_name(old.name + ".pending"))
    migrate(tmp_path, apply=True)
    assert other.exists()
    assert not (home.joinpath(*parts) / "writer.lock").exists()
    assert old.with_name(old.name + ".backup").stat().st_mode & 0o077 == 0
    migrate(tmp_path, apply=True)


def test_private_run(tmp_path, monkeypatch):
    from uuid import UUID

    from scout_core.migration import migrate
    from scout_runner.storage.journal import Run, open_journal, read_status

    workspace = tmp_path / "repo"
    workspace.mkdir()
    monkeypatch.setenv("HOME", str(tmp_path))
    legacy = tmp_path / ".local/state/scout-runner"
    run = Run("input", "config", "start", "deadline", "active")
    with open_journal(workspace, run, root=legacy) as journal:
        identifier = UUID(journal.run_id)
        generation = journal.generation
        with journal.transition("plan", "planned"):
            pass
        with pytest.raises(BlockingIOError):
            migrate(workspace, apply=True)
    import sqlite3

    database = next(legacy.rglob("*.sqlite"))
    with sqlite3.connect(database) as db:
        db.execute("""INSERT INTO stories VALUES
                     (?, 'story', 1, 'active', NULL, NULL, NULL, '{}', 1, NULL)""",
                   (str(identifier),))
        db.execute("""INSERT INTO turns
                    (launch_id, run_id, story_id, provider, version,
                      request_digest, cost_usd)
                    VALUES ('launch', ?, 'story', 'local', '1', 'digest', 0.25)""",
                   (str(identifier),))
    db.close()
    migrate(workspace, apply=False)
    migrate(workspace, apply=True)
    with open_journal(workspace, identifier) as resumed:
        assert resumed.generation == generation + 1
    migrate(workspace, apply=True)
    assert read_status(workspace, identifier)["generation"] == generation + 1
