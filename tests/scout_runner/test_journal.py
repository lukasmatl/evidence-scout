import sqlite3
from dataclasses import replace
from pathlib import Path
from uuid import UUID

import pytest

from scout_runner.storage.journal import Run, open_journal, schedule


def test_reopen_after_failed_projection(tmp_path: Path) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    root = tmp_path / "state"
    run = Run("input", "config", "start", "deadline", "active")
    with open_journal(workspace, run, root=root) as journal:
        identifier = UUID(journal.run_id)
        with (
            pytest.raises(BlockingIOError),
            open_journal(workspace, identifier, root=root),
        ):
            pass
        with journal.transition("plan", "planned") as cursor:
            cursor.execute(
                """
                INSERT INTO stories(run_id,story_id,ordinal,state,
                input_hashes)
                VALUES(?,'A',0,'Pending','{}')
            """,
                (journal.run_id,),
            )
        with (
            pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"),
            journal.transition("launch", "started") as cursor,
        ):
            cursor.execute("UPDATE stories SET state='Running', spent=1")
            cursor.execute(
                """
                INSERT INTO turns(launch_id,run_id,story_id,
                                  provider,version,
                    request_digest)
                VALUES('launch',?,'missing','local','1','digest')
            """,
                (journal.run_id,),
            )
    from scout_runner.storage.journal import _connect

    with _connect(workspace, identifier, root=root, owner=True, preview=True) as probe:
        assert probe.generation == 1
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            with probe.transition("probe", "probe"):
                pass
        with (
            pytest.raises(BlockingIOError),
            open_journal(workspace, identifier, root=root),
        ):
            pass
    with open_journal(workspace, identifier, root=root) as reopened:
        assert reopened.generation == 2
        with (
            pytest.raises(RuntimeError, match="stale"),
            replace(reopened, generation=1).transition("old", "old"),
        ):
            pass
        with (
            pytest.raises(sqlite3.IntegrityError, match="UNIQUE"),
            reopened.transition("plan", "planned"),
        ):
            pytest.fail("duplicate entered projection")
        snapshot = reopened.snapshot()
        assert snapshot["stories"][0]["state"] == "Pending"
        assert snapshot["stories"][0]["spent"] == 0
        assert not snapshot["turns"]
        with reopened.transition("launch", "started") as cursor:
            cursor.execute("UPDATE stories SET state='Running'")
        assert [row["seq"] for row in reopened.snapshot()["events"]] == [1, 2, 3]


def test_external_state(tmp_path: Path) -> None:
    with (
        pytest.raises(ValueError, match="outside"),
        open_journal(tmp_path, UUID(int=0), root=tmp_path / "state"),
    ):
        pass


def test_live_controller(tmp_path: Path) -> None:
    import subprocess
    import sys

    workspace = tmp_path / "repo"
    workspace.mkdir()
    root = tmp_path / "state"
    with open_journal(
        workspace, Run("i", "c", "s", "d", "active"), root=root
    ) as journal:
        subprocess.run(
            [
                sys.executable,
                "-c",
                """
import sys
from pathlib import Path
from uuid import UUID
from scout_runner.storage.journal import open_journal, read_status, request_cancel
workspace, root = map(Path, sys.argv[1:3])
run = UUID(sys.argv[3])
try:
    with open_journal(workspace, run, root=root):
        raise AssertionError("second owner")
except BlockingIOError:
    pass
assert read_status(workspace, run, root=root)["status"] == "active"
request_cancel(workspace, run, root=root)
request_cancel(workspace, run, root=root)
""",
                str(workspace),
                str(root),
                journal.run_id,
            ],
            check=True,
            timeout=15,
        )
        assert journal.snapshot()["runs"][0]["cancel_requested"]
    with open_journal(workspace, UUID(journal.run_id), root=root) as successor:
        assert successor.snapshot()["runs"][0]["cancel_requested"]
        assert len(successor.snapshot()["events"]) == 2
        with (
            pytest.raises(RuntimeError, match="stale"),
            replace(successor, generation=journal.generation).transition(
                "late", "late"
            ),
        ):
            pytest.fail()


def test_report_replay(tmp_path, monkeypatch, capsys):
    import json

    from scout_runner.commands.cli import main

    monkeypatch.setenv("HOME", str(tmp_path))
    repo = tmp_path / "repo"
    repo.mkdir()
    monkeypatch.chdir(repo)
    with open_journal(repo, Run("i", "c", "start", "end", "blocked")) as journal:
        with journal.transition("inputs", "inputs", b'{"inherited":["D"]}') as cursor:
            for index, state in enumerate(("accepted", "accepted", "failed")):
                cursor.execute(
                    "INSERT INTO stories(run_id,story_id,ordinal,state,"
                    "input_hashes) VALUES(?,?,?,?, '{}')",
                    (journal.run_id, str(index), index, state),
                )
            for index, story in enumerate("0012"):
                cursor.execute(
                    "INSERT INTO turns(launch_id,run_id,story_id,provider,version,"
                    "request_digest,process_identity,cost_usd) "
                    "VALUES(?,?,?,?,'1','d','123',?)",
                    (
                        str(index),
                        journal.run_id,
                        story,
                        "a" if index < 2 else "b",
                        1 if index < 3 else None,
                    ),
                )
        for _ in range(2):
            assert main(["report", journal.run_id, "--json"]) == 0
            report = json.loads(capsys.readouterr().out)
            assert report["iterations"] == 4
            assert report["iteration_gap"]
            result = report["aggregate"]
            assert result["inherited"] == result["repaired"] == 1
            assert result["first_turn_acceptance"] == 1 / 3
            assert result["turns_per_accepted_story"] == 2
            assert result["cost_per_accepted_story"] is None
            assert report["providers"]["a"]["cost_per_accepted_story"] == 2


def test_managed_worktree(tmp_path):
    import subprocess

    import pytest

    from scout_runner.commands.cli import create_worktree

    source = (tmp_path / "source").resolve()
    source.mkdir()

    def git(*args):
        return subprocess.check_output(["git", "-C", source, *args])

    git("init")
    git(
        "-c",
        "user.name=test",
        "-c",
        "user.email=test@example.org",
        "commit",
        "--allow-empty",
        "-m",
        "base",
    )
    refs = git("show-ref")
    edit = source / "file"
    edit.write_bytes(b"dirty")
    with pytest.raises(ValueError, match="dirty"):
        create_worktree(source)
    assert edit.read_bytes() == b"dirty"
    edit.unlink()
    candidate = create_worktree(source)
    (candidate / "file").write_bytes(b"candidate")
    assert create_worktree(source) != candidate
    assert (candidate / "file").read_bytes() == b"candidate"
    assert not edit.exists()
    assert git("show-ref") == refs


def test_sibling_controllers_fence_aliases_and_nested_members(tmp_path):
    left = tmp_path / "left"
    right = tmp_path / "right"
    nested = left / "member"
    nested.mkdir(parents=True)
    right.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(left)
    state = tmp_path / "state"
    run = Run("i", "c", "s", "d", "active")
    with (
        schedule(
            ((left, run, 2), (right, run, 3)), workers=2, turn_budget=5, root=state
        ) as (first, second),
    ):
        for journal in (first, second):
            with journal.transition("inputs", "inputs", b"{}"):
                pass
        for conflict in (alias, nested):
            with (
                pytest.raises(BlockingIOError),
                open_journal(conflict, run, root=state),
            ):
                pytest.fail("overlapping writer admitted")
    with open_journal(nested, run, root=state):
        with pytest.raises(BlockingIOError), open_journal(left, run, root=state):
            pytest.fail("ancestor writer admitted")


def test_wave_reserves_total_turns_before_admission(tmp_path):
    run = Run("i", "c", "s", "d", "active")
    assignments = ((tmp_path, run, 2), (tmp_path, run, 3))
    with (
        pytest.raises(ValueError, match="turn budget"),
        schedule(assignments, workers=2, turn_budget=4, root=tmp_path / "state"),
    ):
        pytest.fail("overcommitted")


def test_dispatch_recovery(tmp_path, monkeypatch):
    from scout_runner.storage.journal import query

    monkeypatch.setenv("HOME", str(tmp_path))
    launch = UUID(int=42)
    repo = tmp_path / "repo"
    repo.mkdir()
    with open_journal(repo, Run("i", "c", "s", "d", "active")) as journal:
        run = UUID(journal.run_id)
        with journal.transition(str(launch), "launch_intent") as cursor:
            cursor.execute(
                "INSERT INTO stories(run_id,story_id,ordinal,state,input_hashes,spent) "
                "VALUES(?, 'A', 1, 'active', '{}', 1)",
                (journal.run_id,),
            )
            cursor.execute(
                "INSERT INTO turns(launch_id,run_id,story_id,provider,version,"
                "request_digest) "
                "VALUES(?,?,'A','a','1','d')",
                (str(launch), journal.run_id),
            )
    assert query(repo, run, None)["iterations"] == 0
    with open_journal(repo, run) as journal:
        journal.dispatched(launch, 123)
        with pytest.raises(sqlite3.IntegrityError):
            journal.dispatched(launch, 123)
    result = query(repo, run, None)
    assert result["iterations"] == 1
    assert result["iteration_gap"]


def test_persisted_limit_across_stories(tmp_path, monkeypatch, capsys):
    from types import SimpleNamespace

    from scout_runner.commands import cli

    snapshot = dict(
        runs=[dict(workspace=str(tmp_path))],
        events=[dict(type="inputs", payload='{"iterations":2}')],
        turns=[dict(story_id=name) for name in ("A", "B")],
    )
    journal = SimpleNamespace(snapshot=lambda: snapshot, run_id=str(UUID(int=1)))
    plan = SimpleNamespace(ready=lambda *_: [SimpleNamespace(id="C")])
    monkeypatch.setattr(
        "scout_runner.storage.journal.read_status",
        lambda *_: {"cancel_requested": False},
    )
    for _ in range(2):
        assert cli.drive(journal, plan, None, None, {"A", "B"}, 1) == 3
        assert '"next_story": "C"' in capsys.readouterr().out
    snapshot["events"][0]["payload"] = '{"iterations":0}'
    assert cli.persisted_iterations(snapshot) == 0


def test_reused_pid_blocks_recovery(tmp_path):
    import os

    from scout_runner.execution.reconcile import recover

    workspace = tmp_path / "repo"
    workspace.mkdir()
    run = Run("input", "config", "start", "deadline", "active")
    with open_journal(workspace, run, root=tmp_path / "state") as journal:
        with journal.transition("plan", "planned") as cursor:
            cursor.execute(
                "INSERT INTO stories(run_id,story_id,ordinal,state,input_hashes,spent) "
                "VALUES(?,'A',0,'Running','{}',1)",
                (journal.run_id,),
            )
            cursor.execute(
                "INSERT INTO turns(launch_id,run_id,story_id,provider,version,"
                "request_digest,process_identity) VALUES('launch',?,'A','local','1',"
                "'digest',?)",
                (journal.run_id, str(os.getpid())),
            )
        for preview in (True, False):
            with pytest.raises(ValueError, match="PID reuse"):
                recover(workspace, journal, {}, preview)
            assert journal.snapshot()["stories"][0]["spent"] == 1


def test_shared_runner_authority(tmp_path, monkeypatch):
    import pytest

    from scout_core.storage import storage_path
    from scout_runner.storage.journal import read_status

    monkeypatch.setenv("HOME", str(tmp_path))
    repo = tmp_path / "a/repo"
    sibling = tmp_path / "b/repo"
    for workspace in (repo, sibling):
        workspace.mkdir(parents=True)
    unknown = "00000000-0000-0000-0000-000000000053"
    local = repo / ".evidence-scout/scout-runner"
    local.mkdir(parents=True)
    (local / f"{unknown}.sqlite").touch()
    with pytest.raises(FileNotFoundError):
        read_status(repo, unknown)
    shared = tmp_path / ".evidence-scout/scout-runner"
    assert not shared.parent.exists()
    target = storage_path("scout-runner", private_workspace=repo)
    assert target.parent == shared
    legacy = tmp_path / ".local/state/scout-runner"
    run = Run("i", "c", "start", "end", "blocked")
    with open_journal(repo, run, root=legacy) as writer:
        read_status(repo, writer.run_id)
        with pytest.raises(ValueError, match="migrate"), open_journal(repo, run):
            pass
        with open_journal(sibling, run) as other:
            assert (shared / storage_path(
                "scout-runner", private_workspace=sibling
            ).name / f"{other.run_id}.sqlite").exists()
    assert not target.exists()
