import asyncio
import json
import subprocess
import sys
from uuid import UUID

import pytest
from textual.widgets import OptionList, Static

from scout_runner.storage.journal import Run, open_journal
from scout_runner.tui.app import QueueApp


def test_lazy_help():
    subprocess.run(
        [
            sys.executable,
            "-c",
            """
import sys
from scout_runner.commands.cli import main
try:
    main(["tui", "--help"])
except SystemExit as exc:
    assert exc.code == 0
assert "textual" not in sys.modules
""",
        ],
        check=True,
    )


@pytest.mark.parametrize("initial", ["active", "running", "accepted"])
def test_live_queue(tmp_path, monkeypatch, initial):
    monkeypatch.setenv("HOME", str(tmp_path))
    workspace = tmp_path / "repo"
    workspace.mkdir()
    run = Run("plan", "config", "2026-12-27T00:00:00+00:00", "end", "active")
    with open_journal(workspace, run) as journal:
        payload = dict(
            inherited=["Z", "C"],
            stories=[dict(id=k, title=k) for k in "ZACB"],
            choice={"agent": "codex"},
            queue=[["A", "First"], ["B", "Second"]],
            blockers={"B": ["A"]},
        )
        with journal.transition("inputs", "inputs", json.dumps(payload).encode()) as db:
            db.execute(
                """INSERT INTO stories(run_id,story_id,ordinal,
                state,input_hashes)
                VALUES(?,'A',0,?,'{}')""",
                (journal.run_id, initial),
            )

        async def exercise():
            app = QueueApp(workspace, UUID(journal.run_id))
            async with app.run_test(size=(28, 12)) as pilot:
                queue = app.query_one(OptionList)
                assert queue.highlighted_option.id == (
                    "B" if initial == "accepted" else "A"
                )
                assert [queue.get_option_at_index(i).id for i in range(4)] == list(
                    "ZACB"
                )
                await pilot.press("home")
                assert queue.highlighted_option.prompt.plain.startswith("✓ Z")
                icon = "✓" if initial == "accepted" else "▶"
                assert queue.get_option_at_index(1).prompt.plain.startswith(f"{icon} A")
                if initial == "accepted":
                    return
                await pilot.press("down", "a")
                assert "codex" in app.notice and "new run" in app.notice
                await pilot.press("v", "j", "enter")
                assert queue.highlighted is None and queue.has_focus
                assert "empty" in str(app.query_one("#keys").render())
                await pilot.press("v", "down", "down")
                assert queue.highlighted_option.id == "B"
                assert "waiting for A" in str(queue.highlighted_option.prompt)
                with journal.transition("accepted.A", "accepted") as db:
                    db.execute("UPDATE stories SET state='accepted', spent=1")
                await pilot.pause(0.7)
                assert queue.highlighted_option.id == "B"
                assert "ready" in str(queue.highlighted_option.prompt)
                assert "attempts 1" in str(queue.get_option_at_index(1).prompt)
                assert queue.get_option_at_index(1).prompt.plain.startswith("✓ A")

        asyncio.run(exercise())


def test_inspect_cancel_and_detach(tmp_path, monkeypatch):
    async def locked(self):
        self.notice = "writer lock held"

    monkeypatch.setattr(QueueApp, "preview_resume", locked)
    monkeypatch.setenv("HOME", str(tmp_path))
    workspace = tmp_path / "repo"
    workspace.mkdir()
    run = Run("plan", "config", "2026-12-27T00:00:00+00:00", "end", "active")
    with open_journal(workspace, run) as journal:
        with journal.transition("launch", "launch") as db:
            db.execute(
                """INSERT INTO stories(run_id,story_id,ordinal,
                state,input_hashes)
                VALUES(?,'A',0,'running','{}'),(?,'B',1,'running','{}')""",
                (journal.run_id, journal.run_id),
            )
            db.execute(
                """INSERT INTO turns(launch_id,run_id,story_id,provider,
                version,request_digest)
                VALUES('launch',?,'A','codex','1','digest')""",
                (journal.run_id,),
            )
            db.execute(
                """INSERT INTO evidence VALUES(?,'A','launch','scout-id','candidate-id',
                '["lint"]','observed')""",
                (journal.run_id,),
            )

        async def exercise():
            run_id = UUID(journal.run_id)
            app = QueueApp(workspace, run_id)
            async with app.run_test() as pilot:
                await pilot.press("enter")
                detail = str(app.query_one("#details", Static).render())
                for value in ("candidate-id", "lint", "scout-id"):
                    assert value in detail
                await pilot.press("escape")
                assert app.query_one(OptionList).display
                await pilot.press("down", "enter")
                assert "pending" in str(app.query_one("#details", Static).render())
                await pilot.press("comma")
                assert "+/-10" in str(app.query_one("#status", Static).render())
                await pilot.press("minus")
                assert app.screen.limit == 0
                await pilot.press("escape")
                assert not app.snapshot_data.get("iteration_limit")
                await pilot.press("c", "up", "v", "q")
                assert app.confirming and app.focused is None
                assert app.query_one(OptionList).highlighted_option.id == "B"
                await pilot.press("n", "y")
                assert not journal.snapshot()["runs"][0]["cancel_requested"]
                await pilot.press("q")
            with journal.transition("inputs", "inputs", b'{"iterations":1}'):
                pass
            with journal.transition("accepted", "accepted"):
                pass
            async with QueueApp(workspace, run_id).run_test() as pilot:
                await pilot.press("s", "s")
                async with asyncio.timeout(6):
                    while not pilot.app.notice:
                        await asyncio.sleep(0.05)
                assert "writer lock held" in pilot.app.notice
                await pilot.press("plus")
                async with asyncio.timeout(6):
                    while (
                        pilot.app.snapshot_data["iteration_limit"] != 11
                        or not pilot.app.notice
                    ):
                        await asyncio.sleep(0.05)
                assert pilot.app.snapshot_data["iteration_limit"] == 11
                assert "writer lock held" in pilot.app.notice
                await pilot.press("q")
            with journal.transition("alive", "alive") as db:
                assert db.execute("SELECT status FROM runs").fetchone()[0] == "active"
            assert not journal.snapshot()["runs"][0]["cancel_requested"]
            async with QueueApp(workspace, run_id).run_test() as pilot:
                await pilot.press("c", "y")
                assert journal.snapshot()["runs"][0]["cancel_requested"]
                await pilot.press("q")

        asyncio.run(exercise())


async def capture_workspace(pilot, directory, name, labels):
    import xml.etree.ElementTree as ET

    await pilot.pause()
    svg = pilot.app.export_screenshot(title="Scout")
    visible = "".join(ET.fromstring(svg).itertext()).replace("\xa0", " ")
    for label in labels:
        assert label in visible, label
    if directory:
        directory.mkdir(parents=True, exist_ok=True)
        (directory / f"{name}.svg").write_text(svg)


def test_workspace(tmp_path, monkeypatch):
    import os
    from datetime import UTC, datetime
    from pathlib import Path

    monkeypatch.setenv("HOME", str(tmp_path))
    workspace = tmp_path / "demo"
    workspace.mkdir()
    run = Run("plan", "config", datetime.now(UTC).isoformat(), "end", "active")
    with open_journal(workspace, run) as journal:
        queue = [[f"US-{i:03}", "Verify workspace layout"] for i in range(60)]
        payload = dict(queue=queue, blockers={}, iterations=80)
        with journal.transition("inputs", "inputs", json.dumps(payload).encode()) as db:
            db.executemany(
                "INSERT INTO stories(run_id,story_id,ordinal,"
                "state,input_hashes,spent) VALUES(?,?,?,?,'{}',1)",
                [
                    (journal.run_id, key, i, "accepted" if i < 49 else "running")
                    for i, (key, _) in enumerate(queue[:50])
                ],
            )
            db.execute(
                """INSERT INTO turns(launch_id,run_id,story_id,provider,
                        version,request_digest,usage)
                        VALUES('demo',?,'US-049','codex','1','digest','{"total_tokens":420}')""",
                (journal.run_id,),
            )
            db.execute(
                "UPDATE turns SET started='2026-12-28T10:00:00', "
                "ended='2026-12-28T10:01:00'"
            )
            db.execute(
                """INSERT INTO turns(launch_id,run_id,story_id,provider,
                version,request_digest,started,ended)
                VALUES('retry',?,'US-049','local','1','digest',
                '2026-12-28T10:02:00','2026-12-28T10:02:30')""",
                (journal.run_id,),
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS fragments(sequence INTEGER PRIMARY KEY, "
                "launch TEXT, stream TEXT, fragment TEXT, truncated INTEGER)"
            )
            db.executemany(
                "INSERT INTO fragments VALUES(?,'demo','stdout',?,0)",
                [(i, f"Checking module {i}") for i in range(130)],
            )

            db.executemany(
                "INSERT INTO fragments VALUES(?, 'retry', ?, ?, ?)",
                [
                    (130, "command", "$ verify", 0),
                    (131, "stdout", "long " * 100, 0),
                    (132, "stdout", "", 1),
                ],
            )

        with journal.transition("inspect", "inspect") as db:
            db.execute("""UPDATE stories SET input_hashes='{"criteria":[{"ordinal":1,
            "gates":["lint"]}]}' WHERE story_id='US-049'""")
            db.executemany(
                "INSERT INTO fragments VALUES(NULL,'retry',?,?,0)",
                [
                    ("prompt", "Review assignment"),
                    ("trace", '["root","","started"]'),
                    ("trace", '["child","root","reading"]'),
                ],
            )

        async def inspect(width, height):
            app = QueueApp(workspace, UUID(journal.run_id))
            async with app.run_test(size=(width, height)) as pilot:
                await pilot.press("end", *(["up"] * 10), "enter")
                panel = app.query_one("#details")
                assert "lint pending" in str(panel.render())
                await pilot.press("o")
                assert "verify" in str(panel.render())
                assert "Review assignment" not in str(panel.render())
                await pilot.press("o", "t", "T")
                assert "  reading [child]" in str(panel.render())
                assert panel.parent.has_focus
                await capture_workspace(
                    pilot,
                    Path(os.environ["SCOUT_EVIDENCE"])
                    if os.getenv("SCOUT_EVIDENCE")
                    else None,
                    f"prompt-{width}x{height}",
                    ["Review assignment", "child"],
                )
                packet = json.dumps(
                    dict(instructions="Review assignment", skill="x" * 5000 + "TAIL")
                )
                with journal.transition(f"long-{width}", "inspect") as db:
                    db.execute(
                        "UPDATE fragments SET fragment=? WHERE stream='prompt'",
                        (packet,),
                    )
                await app.poll_queue()
                await pilot.press("o", "O")
                assert "Review assignment" in str(panel.render())
                assert "TAIL" in str(panel.render())
                assert "Provider stdin" in str(panel.render())
                with journal.transition(f"short-{width}", "inspect") as db:
                    db.execute(
                        "UPDATE fragments SET fragment='Review assignment' "
                        "WHERE stream='prompt'"
                    )
                await pilot.press("escape", "down", "enter")
                assert "unavailable" in str(panel.render())
                assert "child" not in str(panel.render())
                assert "Review assignment" not in str(panel.render())

        for size in [(160, 45), (80, 24)]:
            asyncio.run(asyncio.wait_for(inspect(*size), 15))

        async def exercise(width, height):
            app = QueueApp(workspace, UUID(journal.run_id))
            async with app.run_test(size=(width, height)) as pilot:
                tasks = app.query_one(OptionList)
                details = app.query_one("#details").parent
                await pilot.press("end", *(["up"] * 10))
                assert tasks.highlighted_option.id == "US-049"
                assert tasks.scroll_y > 0
                offset = tasks.scroll_y
                labels = ["49/60", "US-049", "q detach"]
                if width == 160:
                    assert tasks.size.width in range(28, 33)
                    assert details.size.width >= 120
                    labels.extend(
                        [
                            "Tasks",
                            "Details",
                            "local",
                            "t420+",
                            "Checking module",
                            "✓",
                        ]
                    )
                else:
                    assert not details.parent.display
                directory = os.getenv("SCOUT_EVIDENCE")
                if width == 80:
                    await pilot.press("enter")
                await pilot.pause()
                assert details.scroll_y == details.max_scroll_y > 0
                labels.extend(
                    [
                        "[Output]",
                        "Verify workspace layout",
                        "local",
                        "Duration: 1m 30s",
                        "Input: unknown",
                        "Iteration 2",
                        "[Shell] verify",
                        "[truncated]",
                    ]
                )
                await capture_workspace(
                    pilot,
                    Path(directory) if directory else None,
                    f"output-{width}x{height}",
                    labels,
                )
                if width == 160:
                    await pilot.press("enter")
                await pilot.press("home", "pagedown")
                await pilot.pause()
                position = details.scroll_y
                with journal.transition(f"more{width}", "more", b"{}") as db:
                    db.execute(
                        "INSERT INTO fragments VALUES(NULL,'retry','stdout',?,0)",
                        (f"Latest {width}",),
                    )
                await app.poll_queue()
                await pilot.pause()
                assert details.scroll_y == position
                assert "New lines" in details.border_subtitle
                await pilot.pause()
                await pilot.press("end")
                await pilot.pause(0.3)
                await pilot.pause()
                assert details.scroll_y == details.max_scroll_y
                assert not details.border_subtitle
                assert details.has_focus and details.scroll_y > 0
                assert "Heartbeat" in str(app.query_one("#details").render())
                await pilot.press("escape")
                assert tasks.has_focus and tasks.scroll_y == offset
                await pilot.press("down", "enter")
                assert "verify" not in str(app.query_one("#details").render())
                await pilot.press("escape", "up", "enter")
                assert "Iteration 1" in str(app.query_one("#details").render())
                assert details.scroll_y == details.max_scroll_y

                await pilot.press("escape", "h")
                assert tasks.option_count == 11
                assert tasks.highlighted_option.id == "US-049"
                await pilot.press("j", "k", "v", "j", "r")
                assert tasks.highlighted_option.id == "retry"
                assert "Checking module" not in str(app.query_one("#details").render())
                await capture_workspace(
                    pilot,
                    Path(directory) if directory else None,
                    f"iterations-{width}x{height}",
                    ["Iterations", "#2", "local", "v tasks", "? help"],
                )
                await pilot.press("question_mark")
                from textual.widgets import Input

                assert isinstance(app.focused, Input)
                await pilot.press(*"qcvhjkr")
                assert app.focused.value == "qcvhjkr"
                await pilot.press("escape")
                assert tasks.has_focus and tasks.highlighted_option.id == "retry"
                await pilot.press("k", "enter")
                assert "verify" not in str(app.query_one("#details").render())
                await pilot.press("escape", "v", "h")
                assert tasks.highlighted_option.id == "US-049"
                assert tasks.option_count == 60

        for size in [(160, 45), (80, 24)]:
            asyncio.run(asyncio.wait_for(exercise(*size), 15))


def test_queue_sizes(tmp_path, monkeypatch):

    monkeypatch.setenv("HOME", str(tmp_path))
    workspace = tmp_path / "repo"
    workspace.mkdir()

    async def exercise(width, height):
        async with asyncio.timeout(10):
            run = Run("plan", "config", "2026-12-27T00:00:00+00:00", "end", "active")
            with open_journal(workspace, run) as journal:
                with journal.transition(
                    "inputs",
                    "inputs",
                    b'{"blockers":{},"queue":[["US-053","Terminal launch"]]}',
                ):
                    pass
                async with QueueApp(workspace, UUID(journal.run_id)).run_test(
                    size=(width, height)
                ) as pilot:
                    assert pilot.app.focused.highlighted_option.id == "US-053"
                    await pilot.press("q")
                assert not journal.snapshot()["runs"][0]["cancel_requested"]

    for size in [(160, 45), (80, 24)]:
        asyncio.run(exercise(*size))


def test_detached_child(tmp_path, monkeypatch, capsys):
    from types import SimpleNamespace

    from scout_runner.commands import cli

    monkeypatch.chdir(tmp_path)
    popen = subprocess.Popen
    children = []

    def launch(command, **kwargs):
        assert "--headless" in command
        assert command[-5:] == [
            "--model",
            "local",
            "--task-range=2-3",
            "--iterations",
            "4",
        ]
        child = popen(
            [
                sys.executable,
                "-c",
                """
import time
from pathlib import Path
print("Scout run 00000000-0000-0000-0000-000000000053", flush=True)
for _ in range(500):
    if Path("release").exists():
        Path("done").touch()
        break
    time.sleep(.01)
""",
            ],
            **kwargs,
        )
        children.append(child)
        return child

    monkeypatch.setattr(subprocess, "Popen", launch)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(QueueApp, "run", lambda self: None)
    args = SimpleNamespace(
        plan="plan", config="config", iterations=None, base_policy=None
    )
    assert not children
    policy = SimpleNamespace(choice={"model": "local"}, iterations=4)
    from scout_runner.tui.app import Preview

    monkeypatch.setattr("scout_runner.stories.read_plan", lambda path: None)
    monkeypatch.setattr(Preview, "run", lambda self: False)
    assert cli.interactive(args, SimpleNamespace(task_range="2-3"), policy) == 0
    assert not children
    monkeypatch.setattr(Preview, "run", lambda self: True)
    assert cli.interactive(args, SimpleNamespace(task_range="2-3"), policy) == 0
    assert len(children) == 1
    assert (
        "scout-runner tui 00000000-0000-0000-0000-000000000053"
        in capsys.readouterr().out
    )
    assert len(children) == 1 and children[0].poll() is None
    (tmp_path / "release").touch()
    assert children[0].wait(timeout=6) == 0
    assert (tmp_path / "done").exists()


def test_controls(tmp_path, monkeypatch):
    import os
    from pathlib import Path

    from scout_runner.storage.journal import pause_control

    monkeypatch.setenv("HOME", str(tmp_path))
    directory = os.getenv("SCOUT_EVIDENCE")

    async def exercise(width, height):
        workspace = tmp_path / str(width)
        workspace.mkdir()
        run = Run("plan", "config", "2026-12-27T00:00:00+00:00", "end", "active")
        with open_journal(workspace, run) as journal:
            with journal.transition(
                "inputs",
                "inputs",
                b'{"iterations":2,"queue":[["A","Verify"]],"blockers":{}}',
            ):
                pass
            pause_control(journal, "boundary")
            with journal.transition("verify", "verify.started") as db:
                db.execute(
                    "INSERT INTO stories(run_id,story_id,ordinal,state,input_hashes) "
                    "VALUES(?, 'A', 0, 'active', '{}')",
                    (journal.run_id,),
                )
            run_id = UUID(journal.run_id)
            app = QueueApp(workspace, run_id)
            async with app.run_test(size=(width, height)) as pilot:
                queue = app.query_one(OptionList)
                assert queue.highlighted_option.prompt.plain.startswith("▶ ")
                await pilot.press("p")
                assert queue.highlighted_option.prompt.plain.startswith("⏸ ")
                assert "⏸" in str(app.query_one("#title").render())
                await pilot.press("minus")
                assert app.snapshot_data["status"] == "pause.requested"
                assert app.snapshot_data["iteration_limit"] == 1
                await capture_workspace(
                    pilot,
                    Path(directory) if directory else None,
                    f"pause-{width}x{height}",
                    ["⏸ Pausing", "Limit 2"],
                )
                pause_control(journal, "boundary")
                await app.poll_queue()
                assert app.snapshot_data["status"] == "paused"
                assert "⏸ Paused" in str(app.query_one("#status").render())
                assert queue.highlighted_option.prompt.plain.startswith("⏸ ")
                await pilot.press("ctrl+c")
                assert app.confirming
                await pilot.press("n", "q")
            assert not journal.snapshot()["runs"][0]["cancel_requested"]
            async with QueueApp(workspace, run_id).run_test(
                size=(width, height)
            ) as pilot:
                await pilot.press("plus")
                assert pilot.app.snapshot_data["iteration_limit"] == 11
                assert pause_control(journal, "resume") == "active"
                await pilot.app.poll_queue()
                queue = pilot.app.query_one(OptionList)
                assert queue.highlighted_option.prompt.plain.startswith("▶ ")
                await pilot.press("ctrl+c", "y")
                assert journal.snapshot()["runs"][0]["cancel_requested"]

    for size in [(160, 45), (80, 24)]:
        asyncio.run(asyncio.wait_for(exercise(*size), 15))


def test_dashboard(tmp_path, monkeypatch):
    import os
    from datetime import UTC, datetime
    from pathlib import Path

    monkeypatch.setenv("HOME", str(tmp_path))

    async def exercise(width, height):
        workspace = tmp_path / "demo"
        workspace.mkdir(exist_ok=True)
        run = Run("plan", "config", datetime.now(UTC).isoformat(), "end", "active")
        with open_journal(workspace, run) as journal:
            payload = dict(
                queue=[["A", "Build"], ["B", "Ship"]],
                inherited=["C"],
                blockers={"B": ["A"]},
                iterations=5,
                repositories={"api": ["A", "B"], "web": ["B"]},
            )
            with journal.transition(
                "inputs", "inputs", json.dumps(payload).encode()
            ) as db:
                db.execute(
                    "INSERT INTO stories(run_id,story_id,"
                    "ordinal,state,input_hashes,spent)"
                    " VALUES(?,'A',0,'running','{}',2)",
                    (journal.run_id,),
                )
                for launch in ("first", "second"):
                    db.execute(
                        """INSERT INTO turns(launch_id,run_id,story_id,provider,
                        version,request_digest,usage) VALUES(?,?,'A','local','1','x',
                        '{"total_tokens":210}')""",
                        (launch, journal.run_id),
                    )
                db.execute(
                    """INSERT INTO evidence VALUES(?,'A','first','check','x',
                           '["lint"]','repair')""",
                    (journal.run_id,),
                )
            app = QueueApp(workspace, UUID(journal.run_id))
            async with app.run_test(size=(width, height)) as pilot:
                queue = app.query_one(OptionList)
                await pilot.press("down", "d")
                panel = app.query_one("#details")
                assert panel.parent.has_focus
                assert queue.highlighted_option.id == "B"
                await capture_workspace(
                    pilot,
                    Path(os.environ["SCOUT_EVIDENCE"])
                    if os.getenv("SCOUT_EVIDENCE")
                    else None,
                    f"dashboard-{width}x{height}",
                    [
                        "Progress dashboard",
                        "1/3 complete",
                        "inherited 1",
                        "blocked 1",
                        "2 used",
                        "3 remaining",
                        "Elapsed",
                        "lint",
                        "Cost incomplete",
                        "Total tokens 420",
                        "api  0/2",
                        "web  0/1",
                        "B waits for A",
                    ],
                )
                with journal.transition(
                    "budget", "budget.changed", b'{"iterations":0}'
                ) as db:
                    db.execute(
                        "UPDATE stories SET state='accepted' WHERE run_id=?",
                        (journal.run_id,),
                    )
                    db.execute(
                        "INSERT INTO stories(run_id,story_id,"
                        "ordinal,state,input_hashes)"
                        " VALUES(?,'B',1,'accepted','{}')",
                        (journal.run_id,),
                    )
                    db.execute(
                        "UPDATE runs SET status='failed' WHERE id=?", (journal.run_id,)
                    )
                async with asyncio.timeout(4):
                    while "3/3 complete" not in str(panel.render()):
                        await pilot.pause(0.1)
                await capture_workspace(
                    pilot,
                    Path(os.environ["SCOUT_EVIDENCE"])
                    if os.getenv("SCOUT_EVIDENCE")
                    else None,
                    f"final-{width}",
                    [
                        "Delivery status failed",
                        "unlimited remaining",
                        "Repairs 1",
                        "api  2/2",
                    ],
                )
                for key in ("d", "escape"):
                    await pilot.press(key)
                    assert queue.has_focus and queue.highlighted_option.id == "B"
                    await pilot.press("d")

    for size in [(160, 45), (80, 24)]:
        asyncio.run(asyncio.wait_for(exercise(*size), 15))


def test_epic(tmp_path, monkeypatch):
    import os
    from pathlib import Path

    import pytest

    from scout_runner.commands.cli import main
    from scout_runner.stories import read_plan, select_range

    if os.getenv("SCOUT_EVIDENCE"):
        monkeypatch.setenv(
            "SCOUT_EVIDENCE", str(Path(os.environ["SCOUT_EVIDENCE"]).resolve())
        )
    monkeypatch.chdir(tmp_path)
    rows = [
        dict(
            id=key,
            title=key,
            description="work",
            acceptanceCriteria=["test"],
            priority=i,
            passes=i == 1,
            dependsOn=list(parent),
        )
        for i, (key, parent) in enumerate(
            zip("ABCD", ["", "A", "B", ""], strict=True), 1
        )
    ]
    for name in ("first", "next"):
        Path(name + ".json").write_text(json.dumps(dict(name=name, userStories=rows)))
    full = read_plan(Path("first.json"))
    assert main(["validate", "--prd", "first.json", "--task-range", "-3"]) == 0
    assert main(["validate", "first.json", "--task-range", "2-"]) == 0
    for extra in [
        ["--prd", "next.json"],
        *[["--task-range", v] for v in ("0-", "3-2", "-5", "-", "x", "3-")],
    ]:
        with pytest.raises(SystemExit) as error:
            main(["validate", "first.json", *extra])
        assert error.value.code == 2
    with pytest.raises(ValueError, match="C requires excluded B"):
        select_range(full, "3-")


def test_failed_checks(tmp_path, monkeypatch):
    import os
    from datetime import UTC, datetime
    from pathlib import Path

    from scout_runner.evidence import completion

    monkeypatch.setenv("HOME", str(tmp_path))
    calls = []

    def inspect(**kwargs):
        return dict(
            candidate_digest="abc123",
            gates=[
                dict(
                    id="lint",
                    outcome="FAIL",
                    repository_ids=["api"],
                    argv=["ruff", "check"],
                    exit_code=1,
                )
            ],
        )

    monkeypatch.setattr(completion, "inspect_run", inspect)
    monkeypatch.setattr(
        "scout_runner.storage.journal.verification_directory", lambda run: None
    )

    def retry(*args):
        calls.append(args)
        return "new-receipt"

    monkeypatch.setattr(completion, "retry_checks", retry)

    async def exercise(w, h):
        root = tmp_path / str(w)
        root.mkdir()
        with open_journal(
            root, Run("plan", "config", datetime.now(UTC).isoformat(), "end", "active")
        ) as journal:
            with journal.transition(
                "inputs",
                "inputs",
                json.dumps(
                    dict(
                        queue=[["A", "Build"]],
                        blockers={},
                        inherited=[],
                        iterations=5,
                        repositories={"api": ["A"]},
                    )
                ).encode(),
            ) as db:
                db.execute(
                    """INSERT INTO stories
(run_id,story_id,ordinal,state,input_hashes) VALUES(?,'A',0,'active','{}')""",
                    (journal.run_id,),
                )
                db.execute(
                    """INSERT INTO turns
(launch_id,run_id,story_id,provider,version,request_digest)
VALUES('first',?,'A','local','1','x')""",
                    (journal.run_id,),
                )
                db.execute(
                    """INSERT INTO evidence VALUES
(?,'A','first','run-original','abc123','["lint"]','repair')""",
                    (journal.run_id,),
                )
            run_id = UUID(journal.run_id)
        app = QueueApp(root, run_id)
        async with app.run_test(size=(w, h)) as pilot:
            await pilot.press("f")
            assert app.focused is app.screen.query_one("VerticalScroll")
            await capture_workspace(
                pilot,
                Path(os.environ["SCOUT_EVIDENCE"]).resolve()
                if os.getenv("SCOUT_EVIDENCE")
                else None,
                f"failure-{w}x{h}",
                [
                    "Candidate abc123",
                    "Repo api",
                    "ruff",
                    "Exit 1",
                    "redacted",
                    "Y confirm",
                ],
            )
            await pilot.press("y", "y")
            for _ in range(50):
                if "new-receipt" in str(app.screen.query_one("Static").render()):
                    break
                await pilot.pause(0.02)
            else:
                raise AssertionError("retry result missing")
            with open_journal(root, run_id) as journal:
                assert len(journal.snapshot()["turns"]) == 1

    for size in [(160, 45), (80, 24)]:
        asyncio.run(asyncio.wait_for(exercise(*size), 15))
    assert len(calls) == 2


def test_retry_receipts(tmp_path, monkeypatch):
    (tmp_path / "home").mkdir()
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    tmp_path = tmp_path / "workspace"
    tmp_path.mkdir()
    from datetime import UTC, datetime
    from hashlib import sha256
    from types import SimpleNamespace

    import pytest

    from scout_runner.evidence import completion as controller

    config = tmp_path / "config"
    config.write_text("local")
    digest = sha256(config.read_bytes()).hexdigest()
    policy = SimpleNamespace(policy=config, gates=[SimpleNamespace(id="lint")])
    monkeypatch.setattr(controller, "read_policy", lambda *_: policy)
    monkeypatch.setattr(controller, "selected_profile", lambda p: p)
    report = dict(
        candidate_digest="abc",
        attempt_id="a",
        session_id="s",
        policy_digest=digest,
        current_applicability={"status": "stale"},
        gates=[dict(id="lint", outcome="FAIL")],
    )
    monkeypatch.setattr(controller, "inspect_run", lambda **kw: report)
    calls = []

    def verify(**kwargs):
        calls.append(kwargs["expected_digest"])
        report["gates"] = [
            dict(id="focused", outcome="PASS"),
            dict(id="suite", outcome="FAIL"),
        ]
        return dict(run_id="second", candidate_digest="abc")

    monkeypatch.setattr(controller, "verify", verify)
    with open_journal(
        tmp_path, Run("plan", "config", datetime.now(UTC).isoformat(), "end", "active")
    ) as journal:
        run = journal.run_id
        with journal.transition(
            "inputs", "inputs", json.dumps({"config": str(config)}).encode()
        ) as db:
            db.execute(
                """INSERT INTO stories
                (run_id,story_id,ordinal,state,input_hashes,attempt_id,session_id)
                VALUES(?,'A',0,'active',?,'a','s')""",
                (run, json.dumps(dict(policy=digest, config=digest))),
            )
            db.execute(
                """INSERT INTO turns
                (launch_id,run_id,story_id,provider,version,request_digest)
                VALUES('first',?,'A','local','1','x')""",
                (run,),
            )
            db.execute(
                """INSERT INTO evidence VALUES
                (?,'A','first','original','abc','["lint"]','repair')""",
                (run,),
            )
        with pytest.raises(BlockingIOError):
            controller.retry_checks(tmp_path, run, "A", "original")
    with pytest.raises(ValueError, match="stale"):
        controller.retry_checks(tmp_path, run, "A", "original")
    report["current_applicability"]["status"] = "matches"
    assert controller.retry_checks(tmp_path, run, "A", "original") == "second"
    with pytest.raises(ValueError, match="superseded"):
        controller.retry_checks(tmp_path, run, "A", "original")
    assert calls == ["abc"]
    with open_journal(tmp_path, run) as journal:
        snapshot = journal.snapshot()
        assert len(snapshot["turns"]) == 1
        assert json.loads(snapshot["evidence"][-1]["gate_ids"]) == ["suite"]
        assert {e["scout_run_id"] for e in snapshot["evidence"]} == {
            "original",
            "second",
        }


def test_repository_tabs(tmp_path, monkeypatch):
    from pathlib import Path

    from scout_runner.tui.app import BatchApp

    monkeypatch.setenv("HOME", str(tmp_path))
    root = tmp_path / "left"
    root.mkdir()
    manifest = tmp_path / "batch.toml"
    cursor = tmp_path / "batch.toml.cursor.json"
    with open_journal(
        root, Run("plan", "config", "2026-12-27T00:00:00+00:00", "end", "active")
    ) as journal:
        payload = dict(
            queue=[[f"A{i}", "Inspect change"] for i in range(70)], blockers={}
        )
        with journal.transition("inputs", "inputs", json.dumps(payload).encode()):
            pass
        state = dict(
            jobs=[[str(root), "main"], [str(tmp_path / "right"), "dev"]],
            children=[journal.run_id],
            results=[0],
        )
        cursor.write_text(json.dumps(state))

        async def exercise(width, height):
            app = BatchApp(manifest)
            async with app.run_test(size=(width, height)) as pilot:
                queue = app.query_one(OptionList)
                await pilot.pause()
                await pilot.press("end")
                await pilot.pause(0.3)
                await pilot.pause()
                offset = queue.scroll_y
                assert offset > 0, (
                    queue.option_count,
                    queue.highlighted,
                    queue.size,
                    queue.max_scroll_y,
                )
                await pilot.press("[", "p", "y")
                assert app.run_id is None and queue.option_count == 0
                await capture_workspace(
                    pilot,
                    Path("../../.ralph-tui/reports/US-062"),
                    f"tabs-{width}",
                    ["left main completed", "▶2 right dev queued", "Read only"],
                )
                await pilot.press("]")
                await pilot.pause()
                assert (
                    queue.highlighted == 69
                    and queue.scroll_y == offset
                    and queue.has_focus
                )
                await pilot.press("2")
                assert app.position == 1
                await app._check_bindings("ctrl+tab")
                assert app.position == 0
                await app._check_bindings("ctrl+shift+tab")
                assert app.position == 1
                await pilot.press("1")
                assert app.position == 0
                assert not journal.snapshot()["runs"][0]["cancel_requested"]

        for size in [(160, 45), (80, 24)]:
            asyncio.run(exercise(*size))
        state["jobs"].pop()
        cursor.write_text(json.dumps(state))

        async def single():
            app = BatchApp(manifest)
            async with app.run_test() as pilot:
                await pilot.press("down", "[", "]", "2")
                assert app.query_one(OptionList).highlighted == 1

        asyncio.run(single())


def test_completed_trace(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    workspace = tmp_path / "repo"
    workspace.mkdir()
    ids = []
    for plan in ("one", "two", "one"):
        run = Run(plan, "config", "2026-12-27T00:00:00+00:00", "end", "active")
        with open_journal(workspace, run) as journal:
            uid = journal.run_id
            ids.append(uid)
            payload = dict(
                inherited=["B"],
                blockers={},
                stories=[dict(id=k, title=k) for k in ["US-001", "B", "C"]],
                queue=[["C", "C"]],
                choice={"agent": "codex"},
            )
            with journal.transition(
                "inputs", "inputs", json.dumps(payload).encode()
            ) as db:
                db.execute(
                    """INSERT INTO stories(run_id,story_id,ordinal,state,input_hashes,
                    attempt_id,receipt)
                    VALUES(?,'US-001',0,'accepted','{}','a','{"attempt_id":"a",
                    "run_id":"verification"}')""",
                    (uid,),
                )
                db.execute(
                    "CREATE TABLE fragments(sequence INTEGER PRIMARY KEY, launch TEXT,"
                    " stream TEXT, fragment TEXT, truncated INTEGER)"
                )
                for launch in ("owned", "later"):
                    db.execute(
                        "INSERT INTO turns(launch_id,run_id,story_id,provider,"
                        "version,request_digest)"
                        " VALUES(?,?,'US-001','codex','1','digest')",
                        (launch, uid),
                    )
                    if len(ids) != 3:
                        db.execute(
                            "INSERT INTO fragments VALUES(NULL,?,'trace',?,0)",
                            (launch, json.dumps(["root", "", launch + uid])),
                        )
                db.execute(
                    "INSERT INTO evidence  "
                    "VALUES(?,'US-001','owned','verification','digest','[]','pass')",
                    (uid,),
                )

    async def inspect():
        for uid in ids:
            app = QueueApp(workspace, UUID(uid))
            async with app.run_test() as pilot:
                panel = app.query_one("#details")
                await pilot.press("home", "t")
                expected = "No trace available" if uid == ids[-1] else "owned" + uid
                assert expected in str(panel.render())
                await pilot.press("down")
                assert "No trace available" in str(panel.render())
                assert "owned" not in str(panel.render())
                await pilot.press("down", "t", "t")
                assert app.trace == 0
                assert app.query_one(OptionList).highlighted_option.id == "C"

    asyncio.run(asyncio.wait_for(inspect(), 20))


def test_current_run_sidebar():
    from scout_runner.tui.app import queue_rows

    run = dict(
        queue=[(key, "Task") for key in "ABC"],
        stories=[
            dict(story_id="A", state="accepted"),
            dict(story_id="B", state="active"),
        ],
        turns=[],
    )
    for width in (None, 26, 40):
        labels = [option.prompt.plain for option in queue_rows(run, width)]
        assert [label[:3] for label in labels] == ["✓ A", "▶ B", "○ C"]
