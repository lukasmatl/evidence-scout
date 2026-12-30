from pathlib import Path

import pytest

from scout_runner.policy import read_policy


def test_policy(tmp_path: Path) -> None:
    config = tmp_path / "runner.toml"
    config.write_text(SAMPLE)
    policy = read_policy(tmp_path, Path(config.name))
    assert policy.policy == tmp_path / "verification.toml"
    assert policy.stories[0][1].editable[0] == tmp_path / "src/pricing"
    (tmp_path / "src").symlink_to(tmp_path.parent)
    with pytest.raises(ValueError, match="stories.US-001.editable"):
        read_policy(tmp_path, Path(config.name))


@pytest.mark.parametrize(
    ("old", "new", "field"),
    [
        ("workers = 1", "workers = true", "workers"),
        ("1200", "0", "timeout_seconds"),
        ("advisory", "unknown", "verification.review"),
        ('"dsh",', '"unknown",', "stories.US-001.providers"),
        ('"codex"', '"unknown"', "provider"),
        ("src/pricing/", "../src", "editable"),
        ("tests/pricing/", "src/", "overlaps"),
        ('app = "."', 'app = "."\nother = "src"', "repositories"),
        ("version = 1", "version = 1\nextra = true", "extra"),
    ],
)
def test_invalid(tmp_path: Path, old: str, new: str, field: str) -> None:
    config = tmp_path / "runner.toml"
    config.write_text(SAMPLE.replace(old, new, 1))
    with pytest.raises(ValueError, match=field):
        read_policy(tmp_path, Path(config.name))


SAMPLE = """
version = 1
provider = "codex"
workers = 1
max_turns = 3
timeout_seconds = 1200
run_timeout_seconds = 5400
skills = ["runner-story"]

[verification]
policy = "verification.toml"
profile = "backend"
review = "advisory"

[repositories]
app = "."

[providers.codex]
executable = "codex"

[providers.claude]
executable = "claude"

[providers.dsh]
executable = "dsh"

[stories.US-001]
editable = ["src/pricing/", "tests/pricing/"]
providers = ["codex", "dsh", "claude"]
criteria = [["pricing-regression"], ["typecheck"]]
"""


def test_entry(tmp_path, monkeypatch, pricing):
    import sys

    from scout_runner.commands import cli

    repo = tmp_path / "repo"
    repo.mkdir()
    for path in tmp_path.glob("*.*"):
        path.rename(repo / path.name)
    monkeypatch.chdir(repo)
    monkeypatch.setenv("HOME", str(tmp_path.parent / tmp_path.name / "home"))
    (tmp_path / "home").mkdir()
    monkeypatch.setattr(cli, "dispatch", lambda *args, **kwargs: 17)
    args = ["run", "prd.json", "--config", "runner.toml"]
    assert cli.main(args) == 17
    for stream in (sys.stdin, sys.stdout):
        monkeypatch.setattr(stream, "isatty", lambda: True)
    for flag in ("--headless", "--no-tui", "--json"):
        assert cli.main([*args, flag]) == 17
    with monkeypatch.context() as patch:
        patch.setitem(sys.modules, "textual", None)
        patch.delitem(sys.modules, "scout_runner.tui.app", raising=False)
        assert cli.main(args) == 17
    from scout_runner.tui.app import Preview, QueueApp

    monkeypatch.setattr(Preview, "run", lambda self: False)
    assert cli.main(args) == 0
    assert not list(tmp_path.rglob("*.sqlite"))
    monkeypatch.setattr(Preview, "run", lambda self: True)
    from scout_runner.storage.journal import query

    seen = []

    def attach(app):
        seen.append(query(app.workspace, app.run_id, None)["queue"])

    monkeypatch.setattr(QueueApp, "run", attach)
    assert cli.main(args) == 0
    assert seen == [[]]


@pytest.fixture
def pricing(tmp_path):
    import json

    (tmp_path / "runner.toml").write_text(SAMPLE)
    (tmp_path / "verification.toml").write_text("""
schema_version = 1
[profiles.backend.repositories.app]
[[profiles.backend.steps]]
id = "pricing-regression"
scope = "repository"
repository = "app"
argv = ["pytest"]
[[profiles.backend.steps]]
id = "typecheck"
scope = "repository"
repository = "app"
argv = ["mypy"]
""")
    (tmp_path / "prd.json").write_text(
        json.dumps(
            dict(
                name="App",
                userStories=[
                    dict(
                        id="US-001",
                        title="Pricing",
                        description="Check prices",
                        priority=1,
                        passes=True,
                        acceptanceCriteria=["Prices", "Types"],
                    )
                ],
            )
        )
    )


def test_coverage(tmp_path: Path, monkeypatch, capsys) -> None:
    import hashlib
    import json

    from scout_runner.coverage import bind_coverage, selected_profile
    from scout_runner.stories import parse_plan

    config = tmp_path / "runner.toml"
    config.write_text(SAMPLE)
    (tmp_path / "verification.toml").write_text("""
schema_version = 1
[profiles.backend.repositories.app]
[[profiles.backend.steps]]
id = "pricing-regression"
scope = "repository"
repository = "app"
argv = ["pytest"]
[[profiles.backend.steps]]
id = "typecheck"
scope = "repository"
repository = "app"
argv = ["mypy"]
""")
    marker = tmp_path / "executed"
    command = f"touch {marker}"
    row = dict(
        id="US-001",
        title="Pricing",
        description="Check prices",
        priority=1,
        passes=False,
        acceptanceCriteria=[command, "Types"],
    )
    plan = parse_plan(json.dumps(dict(name="App", userStories=[row])).encode())
    policy = read_policy(tmp_path, Path(config.name))
    profile = selected_profile(policy)
    first, second = bind_coverage(plan, policy, profile)
    assert first.text_sha256 == hashlib.sha256(command.encode()).hexdigest()
    assert first.gates == ("pricing-regression",)
    assert second.ordinal == 1
    assert second.gates == ("typecheck",)
    from scout_runner.commands.cli import main

    monkeypatch.chdir(tmp_path)
    source = tmp_path / "prd.json"
    source.write_text(
        json.dumps(
            dict(
                name="App",
                userStories=[
                    dict(row, id="old", passes=True),
                    dict(row, dependsOn=["old"]),
                ],
            )
        )
    )
    before = set(tmp_path.iterdir())
    for action in ("validate", "plan"):
        args = [action, source.name, "--config", config.name, "--json"]
        assert main(args) == 0
        output = capsys.readouterr().out
        assert main(args) == 0
        assert capsys.readouterr().out == output
        report = json.loads(output)
        assert report["mappings"][1]["gates"] == ["typecheck"]
    assert report["inherited"] == ["old"]
    assert report["waves"] == [["US-001"]]
    assert set(tmp_path.iterdir()) == before
    assert not marker.exists()
    for replacement, error in [("", "one mapping"), (', ["other"]', "unknown gate")]:
        config.write_text(SAMPLE.replace(', ["typecheck"]', replacement))
        with pytest.raises(ValueError, match=error):
            bind_coverage(plan, read_policy(tmp_path, Path(config.name)), profile)


@pytest.mark.parametrize(
    "child", [True, False, "repair", "unknown", "limit", "terminal"]
)
def test_admission(tmp_path, monkeypatch, child, capsys):
    import hashlib
    import json
    import subprocess

    from scout_runner.evidence.admission import admit
    from scout_runner.storage.journal import Run, open_journal
    from scout_runner.stories import parse_plan

    root = tmp_path / "workspace"
    root.mkdir()
    for name in ("app", "schemas"):
        subprocess.run(["git", "init", "-q", root / name], check=True)
        (root / name / "dirty").write_bytes(b"dirty\xff")
    config = Path("runner.toml")
    (root / config).write_text(
        SAMPLE.replace('app = "."', 'app = "app"\n[references]\nschemas = "schemas"')
        .replace('["src/', '["app/src/')
        .replace('"tests/', '"app/tests/')
    )
    (root / "verification.toml").write_text("""
schema_version = 1
[profiles.backend.repositories.schemas]
[profiles.backend.repositories.app]
[[profiles.backend.steps]]
id = "pricing-regression"
scope = "repository"
repository = "app"
argv = ["test", "-f", "src/pricing/fixed"]
[[profiles.backend.steps]]
id = "typecheck"
scope = "repository"
repository = "app"
argv = ["test", "-f", "src/pricing/fixed"]
""")
    plan = parse_plan(
        json.dumps(
            dict(
                name="App",
                userStories=[
                    dict(
                        id="US-001",
                        title="Price",
                        description="Check",
                        priority=1,
                        passes=False,
                        acceptanceCriteria=["Price", "Types"],
                    )
                ],
            )
        ).encode()
    )
    if child:
        from scout_runner.commands.cli import main

        monkeypatch.chdir(root)
        monkeypatch.setenv("HOME", str(tmp_path))
        skill = root / ".agents/skills/runner-story/SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text("implement")
        binary = root / "child"
        binary.write_text("""#!/bin/sh
case "$1" in
--version) echo v1 ;;
exec) if [ "$2" = "--help" ]; then echo '--json --sandbox'
else
cat >/dev/null
mkdir -p app/src/pricing
touch app/src/pricing/broken
echo '{"type":"turn.completed","usage":{"input_tokens":2,"output_tokens":1}}'
fi ;;
esac
""")
        if child in ("repair", "terminal"):
            binary.write_text(
                binary.read_text().replace(
                    "cat >/dev/null",
                    "if grep -q broken; then touch app/src/pricing/fixed;fi",
                )
            )
        config.write_text(
            config.read_text().replace('["codex", "dsh", "claude"]', '["codex"]')
        )
        binary.chmod(0o755)
        config.write_text(
            config.read_text().replace('executable = "codex"', 'executable = "./child"')
        )
        config.write_text(
            config.read_text()
            + "\n[stories.US-002]"
            + config.read_text().split("[stories.US-001]")[1]
        )
        Path("prd.json").write_text(
            json.dumps(
                dict(
                    name="App",
                    userStories=[
                        dict(
                            id="US-001",
                            title="Price",
                            description="Check",
                            priority=1,
                            passes=False,
                            acceptanceCriteria=["Price", "Types"],
                        ),
                        dict(
                            id="US-002",
                            title="Next",
                            description="Check",
                            priority=1,
                            dependsOn=["US-001"],
                            passes=False,
                            acceptanceCriteria=["Price", "Types"],
                        ),
                    ],
                )
            )
        )
        if child == "limit":
            binary.write_text(binary.read_text().replace("broken", "fixed"))
            data = json.loads(Path("prd.json").read_text())
            data["userStories"].append(
                dict(data["userStories"][1], id="US-003", dependsOn=["US-002"])
            )
            Path("prd.json").write_text(json.dumps(data))
            config.write_text(
                config.read_text()
                + "\n[stories.US-003]"
                + config.read_text().split("[stories.US-002]")[1]
            )
            from uuid import UUID

            from scout_runner.storage.journal import Journal, adjust, query

            reserve = Journal.reserve

            def lower_during_turn(self, *args):
                result = reserve(self, *args)
                if len(self.snapshot()["turns"]) == 2:
                    run_id = UUID(self.run_id)
                    assert adjust(root, run_id, -10, UUID(int=4))["iterations"] == 2
                return result

            monkeypatch.setattr(Journal, "reserve", lower_during_turn)
            args = ["run", "prd.json", "--config", str(config), "--iterations", "12"]
            assert main([*args, "--json"]) == 3
            lines = capsys.readouterr().out.splitlines()
            assert sum('"turn.result"' in line for line in lines) == 2
            assert any(json.loads(line).get("next_story") == "US-003" for line in lines)
            stopped = json.loads(lines[-1])["run_id"]
            for _ in range(2):
                assert main(["pause", stopped]) == 0
                assert query(root, UUID(stopped), None)["status"] == "paused"
            capsys.readouterr()
            folder = root / ".evidence-scout/scout-runner/config.toml"
            folder.parent.mkdir(parents=True, exist_ok=True)
            folder.write_text("iterations=0\nmodel='invalid'")
            assert main(["resume", stopped]) == 3
            folder.unlink()
            assert json.loads(capsys.readouterr().out)["next_story"] == "US-003"
            command = [
                "budget",
                json.loads(lines[-1])["run_id"],
                "+10",
                "--delivery",
                "00000000-0000-4000-8000-000000000001",
            ]
            assert main(command) == 0
            assert main(command) == 0
            run = UUID(command[1])
            status = query(root, run, None)
            assert status["iteration_limit"] == 12
            assert len(status["turns"]) == 3
            assert status["turns"][0]["tokens"] == dict(
                input=2, output=1, total=3
            )
            assert status["output"][0]["iteration"] == 1
            assert (
                query(root, run, None, after=status["output"][-1]["sequence"])["output"]
                == []
            )
            assert status["status"] == "delivered"
            assert adjust(root, run, -10, UUID(int=2))["iterations"] == 3
            assert "continue" not in adjust(root, run, 10, UUID(int=3))
            assert query(root, run, None)["iteration_limit"] == 13
            return
        if child == "terminal":
            import asyncio
            from uuid import UUID

            from scout_runner.storage.journal import query
            from scout_runner.tui.app import QueueApp

            assert (
                main(
                    [
                        "run",
                        "prd.json",
                        "--config",
                        str(config),
                        "--iterations",
                        "1",
                        "--json",
                    ]
                )
                == 3
            )
            lines = capsys.readouterr().out.splitlines()
            run = UUID(json.loads(lines[-1])["run_id"])
            assert any(
                json.loads(line).get("reason") == "iteration_limit" for line in lines
            ), lines[-1]
            assert query(root, run, None)["evidence"][0]["decision"] == "observed"

            async def visit(size):
                async with QueueApp(root, run).run_test(size=size) as pilot:
                    await pilot.press("p")
                    assert pilot.app.snapshot_data["status"] == "pause.requested"
                    await pilot.press("q")

            asyncio.run(asyncio.wait_for(visit((160, 45)), 15))
            assert main(["pause", str(run)]) == 0
            asyncio.run(asyncio.wait_for(visit((80, 24)), 15))
            assert (
                main(["budget", str(run), "+10", "--delivery", str(UUID(int=9))]) == 0
            )
            assert main(["resume", str(run)]) == 0
            assert query(root, run, None)["status"] == "paused"
            assert main(["resume", str(run)]) == 0
            status = query(root, run, None)
            assert status["status"] == "delivered"
            assert status["iteration_limit"] == 11
            for command in ("status", "report", "cancel"):
                assert main([command, str(run), "--json"]) == 0
            assert main(["inspect", str(run), "US-001", "--json"]) == 0
            assert len(status["stories"]) == 2
            assert len(status["turns"]) == 3
            return
        if child == "unknown":
            from scout_runner.execution import supervisor

            async def interrupted(*args, **kwargs):
                raise KeyboardInterrupt

            monkeypatch.setattr(supervisor, "supervise", interrupted)
            assert main(["run", "prd.json", "--config", str(config)]) == 130
            first = capsys.readouterr().out.splitlines()[0]
            assert main(["resume", json.loads(first)["run_id"]]) == 3
            assert "writer identity" in capsys.readouterr().err
            return
        if child == "repair":
            from scout_runner.evidence import completion

            task_finish = completion.finish_attempt

            def interrupt_task(**kwargs):
                task_finish(**kwargs)
                raise KeyboardInterrupt

            monkeypatch.setattr(completion, "finish_attempt", interrupt_task)
            finish = completion.finish_session

            def interrupt(**kwargs):
                finish(**kwargs)
                raise KeyboardInterrupt

            monkeypatch.setattr(completion, "finish_session", interrupt)
        assert main(["run", "prd.json", "--config", str(config), "--json"]) == (
            130 if child == "repair" else 1
        )
        output = capsys.readouterr().out.splitlines()
        run_id = json.loads(output[0])["run_id"]
        if child == "repair":
            monkeypatch.setattr(completion, "finish_attempt", task_finish)
            assert main(["resume", run_id]) == 130
            output.extend(capsys.readouterr().out.splitlines())
        assert main(["inspect", run_id, "US-001", "--json"]) == 0

        assert json.loads(capsys.readouterr().out)["evidence"]
        events = [json.loads(line)["type"] for line in output]
        assert events.count("turn.result") == (3 if child == "repair" else 2)
        if child == "repair":
            assert events.count("accepted") == 2
            monkeypatch.setattr(completion, "finish_session", finish)
            assert main(["resume", run_id, "--preview"]) == 0
            preview = json.loads(capsys.readouterr().out)
            assert preview["pending_action"] == "finish_session"
            assert preview["last_receipt"]
            original = config.read_bytes()
            config.write_bytes(original + b"\n")
            assert main(["resume", run_id]) == 3
            config.write_bytes(original)
            before = main(["status", run_id, "--json"])
            assert before == 0
            snapshot = json.loads(capsys.readouterr().out.splitlines()[-1])
            assert main(["resume", run_id]) == 0
            lines = capsys.readouterr().out.splitlines()
            assert [json.loads(line)["type"] for line in lines] == [
                "review.result",
                "delivered",
            ]
            assert main(["resume", run_id]) == 0
            assert main(["status", run_id, "--json"]) == 0
            resumed = json.loads(capsys.readouterr().out)
            assert resumed["iteration_limit"] == snapshot["iteration_limit"]
            assert resumed["turns"] == snapshot["turns"]
            assert not capsys.readouterr().out
            report = ["report", run_id, "--json"]
            assert main([*report, "--save"]) == 0
            saved = json.loads(capsys.readouterr().out)
            assert "final_receipt" not in saved
            directory = Path(".evidence-scout/scout-runner/runs") / run_id
            path = directory / "report.json"
            reopened = subprocess.check_output(["scout-runner", *report, "--read"])
            assert json.loads(reopened) == saved
            for args in ([*report, "--save"], ["report", "../bad", "--read"]):
                with pytest.raises(SystemExit):
                    main(args)
            data = json.loads(path.read_text())
            for key in ("workspace", "run_id"):
                target = data if key == "workspace" else data["report"]
                original = target[key]
                target[key] = "wrong"
                path.write_text(json.dumps(data))
                with pytest.raises(SystemExit):
                    main([*report, "--read"])
                target[key] = original
            path.unlink()
            path.symlink_to("missing")
            with pytest.raises(SystemExit):
                main([*report, "--read"])
            assert main(["export", run_id]) == 0
            export = ["export", run_id, "--out", "done.json"]
            assert main(export) == 0
            expected = json.loads(Path("prd.json").read_bytes())
            for story in expected["userStories"]:
                story["passes"] = True
            assert json.loads(Path("done.json").read_bytes()) == expected
            assert main(export) == 3
            assert main([*export[:-1], "prd.json"]) == 3
            with Path("prd.json").open("a") as source:
                source.write(" ")
            assert main([*export[:-1], "stale.json"]) == 3
            assert not Path("stale.json").exists()
            return
        assert events[-1] == "verify.result"
        assert "accepted" not in events
        return
    run = Run(
        plan.source_hash,
        hashlib.sha256((root / config).read_bytes()).hexdigest(),
        "s",
        "d",
        "active",
    )
    with open_journal(root, run, root=tmp_path) as journal:
        from scout_runner.storage.journal import pause_control

        for _ in range(2):
            assert pause_control(journal, "request") == "paused"
        assert pause_control(journal, "boundary") == "paused"
        import sqlite3
        from concurrent.futures import ThreadPoolExecutor
        from types import SimpleNamespace

        database = journal._db.execute("PRAGMA database_list").fetchone()[2]

        def observer(_):
            connection = sqlite3.connect(database)
            try:
                peer = SimpleNamespace(_db=connection, run_id=journal.run_id)
                return pause_control(peer, "resume")
            finally:
                connection.close()

        with ThreadPoolExecutor(2) as pool:
            assert list(pool.map(observer, range(2))) == ["active", "active"]
        assert (
            journal._db.execute(
                "SELECT count(*) FROM events WHERE type='resumed'"
            ).fetchone()[0]
            == 1
        )
        assert pause_control(journal, "boundary") == "active"
        assert pause_control(journal, "request") == "pause.requested"
        session, attempt = admit(journal, config, plan)
        with pytest.raises(BlockingIOError), open_journal(root, run, root=tmp_path):
            pytest.fail()
        row = journal.snapshot()["stories"][0]
        assert (row["session_id"], row["attempt_id"]) == (session, attempt)
        from scout_runner.storage.journal import verification_directory
        sessions = verification_directory(journal.snapshot()) / "sessions"
        saved = json.loads((sessions / f"{session}.json").read_bytes())
        assert saved["session"]["members"][1]["role"] == "reference"
        from scout_runner.evidence import completion

        fixed = root / "app/src/pricing/fixed"
        fixed.parent.mkdir(parents=True)

        def assess():
            return completion.complete(journal, config, "US-001")

        with pytest.raises(ValueError, match="unfinished"):
            completion.complete(journal, config)
        assert assess()["failed_ids"] == ["pricing-regression", "typecheck"]
        fixed.touch()
        finish = completion.finish_attempt

        def edit(**kwargs):
            fixed.write_text("changed")
            return finish(**kwargs)

        monkeypatch.setattr(completion, "finish_attempt", edit)
        with pytest.raises(Exception, match="candidate|workspace"):
            assess()
        monkeypatch.setattr(completion, "finish_attempt", finish)
        assert assess()
        assert (
            json.loads(journal.snapshot()["stories"][0]["receipt"])["attempt_id"]
            == attempt
        )
        assert (
            json.loads(row["input_hashes"])["policy"]
            == saved["session"]["frozen_policy_digest"]
        )
        accepted = journal.snapshot()["stories"]
        fixed.unlink()
        assert not completion.complete(journal, config)
        assert journal.snapshot()["stories"] == accepted
        fixed.touch()
        assert completion.complete(journal, config)
        assert journal.snapshot()["runs"][0]["final_receipt"]
        journal._db.execute("UPDATE runs SET cancel_requested=1")
        journal._db.commit()
        assert pause_control(journal, "boundary") == "cancelled"
        assert pause_control(journal, "resume") == "cancelled"
        for name in ("app", "schemas"):
            assert (root / name / "dirty").read_bytes() == b"dirty\xff"


def test_task_scope(tmp_path: Path) -> None:
    from code_scout.verification.contracts import (
        CapturedFile,
        CapturedMember,
        MemberRole,
        WorkspaceCheckpoint,
    )
    from scout_runner.evidence.scope import check_scope

    config = tmp_path / "runner.toml"
    config.write_text(SAMPLE)
    policy = read_policy(tmp_path, Path(config.name))
    directory = tmp_path / "src/pricing"
    directory.mkdir(parents=True)
    (directory / "link").symlink_to(tmp_path.parent)

    def capture(*names: str) -> WorkspaceCheckpoint:
        files = tuple(CapturedFile(name, "hash", 420, 1) for name in names)
        member = CapturedMember("app", MemberRole.EDITABLE, "id", files, (), "")
        return WorkspaceCheckpoint(members=(member,))

    def check(old: WorkspaceCheckpoint, new: WorkspaceCheckpoint) -> None:
        check_scope(policy, policy.stories[0][1], old, new, (directory / "gate",))

    with pytest.raises(ValueError, match="reserved state"):
        check(capture(), capture("src/pricing/.evidence-scout/config.toml"))

    valid = capture("src/pricing/new")
    check(capture(), valid)
    check(valid, capture())
    for name in ("src/pricing2/x", "src/pricing/gate", "src/pricing/link/x"):
        with pytest.raises(ValueError):
            check(capture(), capture(name))
        with pytest.raises(ValueError):
            check(capture(name), valid)


def test_assignment(tmp_path, monkeypatch):
    import hashlib
    import json

    from scout_runner.assignment import render_assignment
    from scout_runner.stories import Story

    config = tmp_path / "runner.toml"
    config.write_text(SAMPLE)
    policy = read_policy(tmp_path, Path(config.name))
    story = Story("US-001", "Title", "Task", ("one", "two"), 1, False, "", (), {})

    def render(limit, repair=None):
        return render_assignment(
            story,
            policy,
            tmp_path,
            (config,),
            session_id="s",
            change_id="c",
            remaining_turns=2,
            remaining_seconds=60,
            max_bytes=limit,
            repair=repair,
        )

    with pytest.raises(ValueError, match="required skill"):
        render(5000)
    from ai_factory.commands.cli import main

    monkeypatch.setenv("HOME", str(tmp_path))
    args = ["equip", "install", "--pack", "engineering", "--scope", "project"]
    assert main([*args, "--workspace", str(tmp_path)]) == 0
    installed = tmp_path / ".agents/skills/runner-story/SKILL.md"
    packet = json.loads(
        render_assignment(
            story,
            policy,
            installed.parent.parent,
            (config,),
            session_id="s",
            change_id="c",
            remaining_turns=2,
            remaining_seconds=60,
            max_bytes=15000,
        )
    )
    body = installed.read_bytes()
    assert packet["skills"] == [
        {
            "source": str(installed),
            "content": body.decode(),
            "sha256": hashlib.sha256(body).hexdigest(),
        }
    ]
    assert b"skill-tools.js" not in body
    assert b"Never start another attempt" in body

    skill = tmp_path / "runner-story/SKILL.md"
    skill.parent.mkdir()
    skill.write_bytes(b"work\r\n")
    data = render(5000)
    packet = json.loads(data)
    assert [s["content"] for s in packet["skills"]] == ["work\r\n"]
    assert packet["criteria"][1]["gates"] == ["typecheck"]
    assert packet["impact"]["omitted"]["graph"] == "no retained verification"
    member = dict(
        repository_root=str(tmp_path),
        changed_symbols=[
            dict(path="src/pricing/a.py", name="price"),
            dict(path="tests/private.py", name="secret"),
        ],
    )
    repair = dict(scoped_delta=[], task_window=dict(members=[member]))
    enriched = render(5000, repair)
    assert b"secret" not in enriched
    assert json.loads(enriched)["impact"]["changed_symbols"][0]["name"] == "price"
    member["changed_symbols"][0]["name"] = "é" * 4500
    assert (
        json.loads(render(15000, repair))["impact"]["omitted"]["graph"] == "byte limit"
    )
    assert render(len(data)) == data
    with pytest.raises(ValueError, match="byte limit"):
        render(len(data) - 1)
    skill.write_text("changed")
    assert json.loads(render(5000))["inputs_sha256"] != packet["inputs_sha256"]


def test_batch_dispatch(tmp_path, monkeypatch):
    import json
    from threading import Barrier

    from scout_runner.commands.cli import main
    from scout_runner.evidence import admission

    (tmp_path / "home").mkdir()
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    manifest = tmp_path / "batch.toml"
    jobs = ""
    for name in ("left", "right"):
        root = tmp_path / name
        root.mkdir()
        (root / "runner.toml").write_text(SAMPLE)
        (root / "verification.toml").write_text("""
schema_version = 1
[profiles.backend.repositories.app]
[[profiles.backend.steps]]
id = "pricing-regression"
scope = "repository"
repository = "app"
argv = ["pytest"]
[[profiles.backend.steps]]
id = "typecheck"
scope = "repository"
repository = "app"
argv = ["mypy"]
""")
        story = dict(
            id="US-001",
            title="Price",
            description="Check",
            priority=1,
            passes=False,
            acceptanceCriteria=["Price", "Types"],
        )
        (root / "prd.json").write_text(json.dumps(dict(name=name, userStories=[story])))
        jobs += f"""
[[jobs]]
workspace = "{name}"
prd = "{name}/prd.json"
config = "{name}/runner.toml"
"""
    barrier = Barrier(2)
    seen = []

    def observe(journal, config, plan):
        workspace = Path(journal.snapshot()["runs"][0]["workspace"])
        assert workspace.name == plan.name
        assert (workspace / config).is_file()
        seen.append(plan.name)
        barrier.wait(timeout=5)
        raise ValueError("stop before provider")

    monkeypatch.setattr(admission, "admit", observe)
    args = ["batch", str(manifest), "--workers", "2"]
    manifest.write_text("turn_budget = 5\n" + jobs)
    with pytest.raises(SystemExit):
        main(args)
    (tmp_path / "alias").symlink_to(tmp_path / "left")
    manifest.write_text(jobs.replace("right", "alias"))
    with pytest.raises(SystemExit):
        main(args)
    assert not seen
    manifest.write_text(jobs)
    assert main(args) == 3
    assert sorted(seen) == ["left", "right"]

    import subprocess

    from scout_runner.execution import reconcile

    for name in ("left", "right"):
        subprocess.run(["git", "init", "-q", str(tmp_path / name)], check=True)
    seen.clear()

    def fail(journal, config, plan):
        seen.append(plan.name)
        raise ValueError("local failure")

    monkeypatch.setattr(admission, "admit", fail)
    ordered = args[:2]
    assert main(ordered) == 3
    assert seen == ["left"]
    assert main([*ordered, "--continue-on-failure"]) == 3
    assert seen == ["left", "left", "right"]

    def cancel(journal, config, plan):
        seen.append(plan.name)
        raise KeyboardInterrupt

    monkeypatch.setattr(admission, "admit", cancel)
    assert main(ordered) == 130
    cursor = manifest.with_name("batch.toml.cursor.json")
    child = json.loads(cursor.read_text())["children"][0]

    def recover(root, run_id):
        assert str(run_id) == child
        seen.append(root.name + "-resume")
        return 0

    monkeypatch.setattr(reconcile, "resume", recover)
    monkeypatch.setattr(admission, "admit", fail)
    assert main([*ordered, "--resume"]) == 3
    assert seen[-3:] == ["left", "left-resume", "right"]
    assert main([*ordered, "--resume"]) == 3
    assert len(seen) == 6
    manifest.write_text(jobs + "\n# changed")
    with pytest.raises(SystemExit):
        main([*ordered, "--resume"])


def test_budget_clamps():
    from scout_runner.storage.journal import adjusted_limit

    assert adjusted_limit(70, 46, -10) == 60
    assert adjusted_limit(50, 46, -10) == 46
    assert adjusted_limit(5, 0, -10) == 1
    assert adjusted_limit(0, 46, 10) == adjusted_limit(0, 46, -10) == 0


def test_reconcile_counts(tmp_path):
    from scout_runner.storage.report import progress

    inputs = dict(
        queue=[[str(i), "story"] for i in range(40)],
        inherited=["0"],
        total=0,
        plan=str(tmp_path / "missing"),
        source_hash="original",
    )
    rows = [dict(story_id=str(i), state="accepted") for i in range(40)]
    result = progress(inputs, rows * 2, 46, 70)
    assert result["display"] == "40/40 [46/70]"
    assert result["tracker_drift"] and result["stale_total"]


def test_activity_clock():
    import json

    from scout_runner.storage.activity import observe

    row = [
        json.dumps(
            dict(heartbeat=100, since=1, last_output=2, phase="test", command="pytest")
        )
    ]
    quiet = observe(row, "active", 115)
    assert quiet["health"] == "alive" and quiet["elapsed_seconds"] == 114
    assert quiet["command"] == "pytest" and quiet["last_output"] == 2
    assert observe(row, "active", 116)["health"] == "stale"
    assert observe(row, "active", 101, False)["health"] == "disconnected"
    assert observe(row, "delivered", 120)["health"] == "finished"
    assert observe(row, "delivered", 120)["command"] is None


def test_fragment_pressure(tmp_path):
    import sqlite3
    from threading import Thread
    from types import SimpleNamespace

    from scout_runner.storage.activity import Activity

    with sqlite3.connect(tmp_path / "activity.db") as db:
        db.execute("CREATE TABLE runs(generation INTEGER)")
        db.execute("INSERT INTO runs VALUES(1)")
        db.commit()
        with Activity(SimpleNamespace(_db=db, generation=1)) as activity:
            activity.begin("launch")
            emit = activity.stream("stdout", ("private-value",))
            emit(b"hello private-\x1b[")
            emit(b"31mvalue\n")
            db.execute("BEGIN IMMEDIATE")
            worker = Thread(target=emit, args=(b"x" * 180000,))
            worker.start()
            worker.join(2)
            db.rollback()
            assert not worker.is_alive()
        rows = db.execute(
            "SELECT fragment,truncated FROM fragments ORDER BY sequence"
        ).fetchall()
        assert rows[0][0] == "hello "
        assert rows[1][0] == "[REDACTED]\n"
        assert len(rows) == 129 and rows[-1][1]


def test_agent(tmp_path, pricing, monkeypatch, capsys):
    import asyncio
    import json
    import os

    from test_tui import capture_workspace
    from textual.widgets import OptionList

    from scout_runner.commands.cli import main
    from scout_runner.stories import read_plan
    from scout_runner.tui.app import Preview

    directory = (
        Path(os.environ["SCOUT_EVIDENCE"]).resolve()
        if os.getenv("SCOUT_EVIDENCE")
        else None
    )
    monkeypatch.chdir(tmp_path)
    path = Path("prd.json")
    path.write_text(path.read_text().replace("true", "false"))
    args = [
        "plan",
        "prd.json",
        "--config",
        "runner.toml",
        "--agent",
        "claude",
        "--model",
        "sonnet",
    ]
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["providers"]["US-001"] == ["claude"]
    with pytest.raises(SystemExit):
        main(args + ["--variant", "high"])

    async def exercise(w, h):
        async with asyncio.timeout(10):
            app = Preview(read_plan(path), read_policy(tmp_path, Path("runner.toml")))
            async with app.run_test(size=(w, h)) as pilot:
                await pilot.press("a", *"claude", "escape")
                assert app.policy.choice is None
                await pilot.press("a", *"codex gpt-5 high", "enter")
                assert isinstance(app.focused, OptionList)
                await capture_workspace(
                    pilot, directory, f"agent-{w}x{h}", ["codex gpt-5 high", "Pricing"]
                )
                original = Path("runner.toml").read_bytes()
                await pilot.press("comma", "end", "backspace", "minus", "1", "enter")
                assert "nonnegative" in str(app.query_one("#status").render())
                await pilot.press("escape")
                assert isinstance(app.focused, OptionList)
                assert app.policy.iterations == 0
                await pilot.press("comma", "end", "backspace", "7", "enter")
                assert app.policy.iterations == 7
                assert isinstance(app.focused, OptionList)
                await pilot.press("comma")
                assert app.focused.id == "settings"
                await capture_workspace(
                    pilot,
                    directory,
                    f"settings-{w}x{h}",
                    ["Policy caps", "codex gpt-5 high"],
                )
                await pilot.press("escape", "s")
                assert Path("runner.toml").read_bytes() == original
            assert app.return_value

    for size in [(160, 45), (80, 24)]:
        asyncio.run(exercise(*size))


def test_workspace_timeout(tmp_path, monkeypatch):
    home = tmp_path / "global"
    monkeypatch.setenv("SCOUT_RUNNER_HOME", str(home))
    home.mkdir()
    (home / "config.toml").write_text("timeout_seconds=60")
    config = tmp_path / "runner.toml"
    config.write_text(SAMPLE.replace("timeout_seconds = 1200", ""))
    assert read_policy(tmp_path, Path(config.name)).timeout_seconds == 60
    folder = tmp_path / ".evidence-scout/scout-runner/config.toml"
    folder.parent.mkdir(parents=True)
    folder.write_text("timeout_seconds=30")
    assert read_policy(tmp_path, Path(config.name)).timeout_seconds == 30
    config.write_text(SAMPLE)
    assert read_policy(tmp_path, Path(config.name)).timeout_seconds == 1200


def test_jobs(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from scout_runner.policy import resolve_job

    monkeypatch.setenv("SCOUT_RUNNER_HOME", str(tmp_path))
    (tmp_path / "config.toml").write_text("iterations=8")
    plan = SimpleNamespace(stories=[])
    for name, limit in [("one", 0), ("two", 4)]:
        root = tmp_path / name
        folder = root / ".evidence-scout/scout-runner/config.toml"
        folder.parent.mkdir(parents=True)
        folder.write_text(f"iterations={limit}\nagent='codex'\nmodel='gpt-5'")
        (root / "runner.toml").write_text(SAMPLE)
        base = read_policy(root, Path("runner.toml"))
        job = resolve_job(root, plan, base)
        assert job.iterations == limit and job.max_turns == 3
        assert job.sources["model"] == str(folder)
        override = resolve_job(root, plan, base, iterations=2, model="gpt-5.4")
        assert override.iterations == 2 and override.choice["model"] == "gpt-5.4"
        for key in ("journal", "verification.policy", "providers.codex.command"):
            folder.write_text(f"{key}='redirect'")
            with pytest.raises(ValueError):
                resolve_job(root, plan, read_policy(root, Path("runner.toml")))
