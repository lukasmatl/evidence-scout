import asyncio
import json
import sys
from datetime import UTC, datetime
from uuid import UUID, uuid4

from scout_runner.execution.pause import LivePause
from scout_runner.execution.supervisor import supervise
from scout_runner.providers.codex_usage import SessionUsage
from scout_runner.storage.journal import (
    Run,
    continue_live,
    open_journal,
    pause_control,
    request_pause,
)


def test_running_process_pauses(tmp_path):
    async def exercise(journal):
        identifier = UUID(journal.run_id)
        pause_control(journal, "boundary")
        request_pause(tmp_path, identifier)
        script = """
import time
with open('ticks', 'ab', buffering=0) as f:
    for _ in range(60):
        f.write(b'x')
        time.sleep(0.02)
"""
        ticks = tmp_path / "ticks"

        async def until(predicate):
            async with asyncio.timeout(4):
                while not predicate():
                    await asyncio.sleep(0.02)

        def suspended():
            return (
                journal._db.execute("SELECT status FROM runs").fetchone()[0]
                == "suspended"
            )

        task = asyncio.create_task(
            supervise(
                [sys.executable, "-c", script],
                cwd=tmp_path,
                env={"LANG": "C"},
                prompt=b"",
                timeout=6,
                decode=lambda line: None,
                emit=lambda event: None,
                journal=tmp_path
                / ".evidence-scout/scout-runner/runs"
                / str(identifier)
                / "journal.sqlite",
                pause=LivePause(journal),
            )
        )
        await until(suspended)
        assert not ticks.exists()
        continue_live(tmp_path, identifier)
        await until(lambda: ticks.exists() and ticks.stat().st_size >= 3)
        request_pause(tmp_path, identifier)
        await until(suspended)
        size = ticks.stat().st_size
        await asyncio.sleep(0.25)
        assert ticks.stat().st_size == size and not task.done()
        continue_live(tmp_path, identifier)
        assert await task == 0
        assert ticks.stat().st_size == 60

    with open_journal(
        tmp_path, Run("p", "c", datetime.now(UTC).isoformat(), "end", "active")
    ) as journal:
        asyncio.run(exercise(journal))


def test_codex_session_meter(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    now = datetime.now(UTC)
    session = str(uuid4())
    folder = tmp_path / "sessions" / now.astimezone().strftime("%Y/%m/%d")
    folder.mkdir(parents=True)
    file = folder / f"rollout-demo-{session}.jsonl"

    def event(n):
        return (
            json.dumps(
                dict(
                    type="event_msg",
                    payload=dict(
                        type="token_count",
                        info=dict(
                            total_token_usage=dict(input_tokens=n, output_tokens=3)
                        ),
                    ),
                )
            )
            + "\n"
        )

    meter = SessionUsage(session, tmp_path, now)
    assert meter.poll() is None
    file.write_text(
        json.dumps(
            dict(
                type="session_meta",
                payload=dict(id=session, source="exec", cwd=str(tmp_path)),
            )
        )
        + "\n"
        + event(10)
        + event(20)[:25]
    )
    assert meter.poll()["total_tokens"] == 13
    with file.open("a") as stream:
        stream.write(event(20)[25:])
    assert meter.poll()["total_tokens"] == 23
    assert meter.poll()["input_tokens"] == 20
    assert SessionUsage(session, tmp_path.parent, now).poll() is None
    assert SessionUsage("../invalid", tmp_path, now).poll() is None


def test_p_continues_same_controller(tmp_path):
    from scout_runner.tui.app import QueueApp

    async def exercise(journal):
        with journal.transition(
            "inputs", "inputs", b'{"queue":[["A","Task"]],"blockers":{}}'
        ) as db:
            db.execute(
                "INSERT INTO stories(run_id,story_id,ordinal,state,input_hashes) "
                "VALUES(?, 'A', 0, 'active', '{}')",
                (journal.run_id,),
            )
        pause_control(journal, "boundary")
        app = QueueApp(tmp_path, UUID(journal.run_id))
        async with app.run_test() as pilot:
            await pilot.press("p")
            assert LivePause(journal).poll() == "suspended"
            await app.poll_queue()
            await pilot.press("p")
            assert app.snapshot_data["status"] == "active"
            assert not app.confirming

    with open_journal(
        tmp_path, Run("p", "c", datetime.now(UTC).isoformat(), "end", "active")
    ) as journal:
        asyncio.run(exercise(journal))


def test_stopped_controller():
    from scout_runner.storage.activity import observe
    from scout_runner.tui.app import display_status

    data = observe(('{"phase":"stopped","heartbeat":10}',), "pause.requested", 30)
    assert display_status(dict(status="pause.requested", activity=data)) == "stopped"
    assert display_status(dict(status="paused", activity=data)) == "paused"
