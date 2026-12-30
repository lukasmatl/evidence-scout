import asyncio
from dataclasses import dataclass
from types import SimpleNamespace
from uuid import UUID

from textual.widgets import Input, OptionList

from scout_runner.storage.journal import Run, open_journal, query
from scout_runner.tui.app import IterationLimit, Preview, QueueApp


def test_preview_budget():
    @dataclass
    class Settings:
        provider: str = "codex"
        iterations: int = 0

    async def exercise():
        plan = SimpleNamespace(
            name="Demo",
            stories=[
                SimpleNamespace(id=key, title=key, inherited=False) for key in "AB"
            ],
        )
        app = Preview(plan, Settings())
        async with app.run_test() as pilot:
            await pilot.press("down", "plus")
            assert isinstance(app.screen, IterationLimit)
            assert app.screen.query_one(Input).value == "10"
            await pilot.press("enter", "plus")
            assert app.policy.iterations == 20
            await pilot.press("minus", "i", "7", "enter")
            assert app.policy.iterations == 7
            assert app.query_one(OptionList).highlighted_option.id == "B"
            assert not app.started
            await pilot.press("s")
        assert app.return_value

    asyncio.run(exercise())


def test_live_budget(tmp_path):
    async def exercise(run_id):
        app = QueueApp(tmp_path, run_id)
        async with app.run_test() as pilot:
            await pilot.press("i", "1", "enter")
            assert isinstance(app.screen, IterationLimit)
            await pilot.press("backspace", "5", "enter")
            assert app.snapshot_data["iteration_limit"] == 5
            await pilot.press("plus")
            assert query(tmp_path, run_id, None)["iteration_limit"] == 15
            await pilot.press("minus", "minus")
            assert app.snapshot_data["iteration_limit"] == 2
            await pilot.press("i", "0", "enter")
            assert app.snapshot_data["iteration_limit"] == 0
            assert app.snapshot_data["status"] == "paused"
            await pilot.press("plus", "enter")
            assert query(tmp_path, run_id, None)["iteration_limit"] == 12

    run = Run("plan", "config", "2026-12-27T00:00:00+00:00", "end", "paused")
    with open_journal(tmp_path, run) as journal:
        with journal.transition(
            "inputs", "inputs", b'{"iterations":0,"queue":[["A","Task"]],"blockers":{}}'
        ) as db:
            db.execute(
                "INSERT INTO stories(run_id,story_id,ordinal,state,input_hashes) "
                "VALUES(?, 'A', 0, 'active', '{}')",
                (journal.run_id,),
            )
            db.executemany(
                "INSERT INTO turns(launch_id,run_id,story_id,provider,"
                "version,request_digest) "
                "VALUES(?,?,'A','codex','1','digest')",
                [(str(i), journal.run_id) for i in range(2)],
            )
        asyncio.run(exercise(UUID(journal.run_id)))
