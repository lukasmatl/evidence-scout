import pytest

from ai_factory.setup_all import plan_setup
from ai_factory.setup_state import SetupSession


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))


def test_navigation(tmp_path):
    calls = []
    state = SetupSession(tmp_path, plan_setup, lambda *args: calls.append(args))
    state.detect("provider", "codex", "local executable")
    state.next()
    state.edit("provider", "claude")
    state.back()
    assert state.choice("provider") == "claude"
    assert state.sources["provider"] == "local executable"
    state.preview()
    state.edit("prd", "tasks.md")
    assert state.plan is None and state.choice("provider") is None
    state.edit("runner-draft", "draft.json")
    state.edit("workspace", tmp_path / "other")
    assert state.choice("prd") is None and not state.defaults
    state.cancel()
    with pytest.raises(RuntimeError):
        state.confirm()
    assert not calls and not list(tmp_path.iterdir())


def test_runner_only(tmp_path):
    state = SetupSession(tmp_path, plan_setup, lambda *args: None, runner_only=True)
    assert list(state.preview()) == ["scout-runner"]
    state.edit("provider", "unknown")
    assert state.errors and state.plan is None
    with pytest.raises(ValueError):
        state.preview()
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("cancel", ["escape", "ctrl+c", None])
def test_shell(tmp_path, cancel):
    import asyncio

    pytest.importorskip("textual")
    from textual.widgets import Button, Input, OptionList, Static

    from ai_factory.setup_tui import Choice, SetupWizard, Step

    choices = tuple(
        Choice(
            f"Item {i}",
            "long description " * 8,
            i == 2,
            "missing tool" if i == 3 else "",
        )
        for i in range(1, 13)
    )
    app = SetupWizard(
        [
            Step("Provider", "Select one", "Which provider?", choices, "Item 2"),
            Step("Workspace", str(tmp_path / ("a" * 110)), "Where?"),
        ]
    )

    async def exercise():
        async with app.run_test(size=(80, 24)) as pilot:
            menu = app.query_one(OptionList)
            assert menu.has_focus and menu.highlighted == 1
            assert "detected" in str(menu.get_option_at_index(1).prompt)
            assert menu.get_option_at_index(2).disabled
            await pilot.press("down")
            assert menu.highlighted == 3
            await pilot.press("up", "3", "enter")
            assert app.index == 0
            assert "missing tool" in str(app.query_one("#hint", Static).content)
            await pilot.press("1", "0")
            assert app.index == 0
            await pilot.press("enter", "4", "2")
            field = app.query_one(Input)
            assert field.has_focus and field.value == "42"
            await pilot.press("tab")
            assert app.query_one(Button).has_focus
            await pilot.press("shift+tab")
            assert field.has_focus
            await pilot.resize_terminal(120, 40)
            await pilot.press("tab", "enter")
            assert menu.has_focus and menu.highlighted == 9
            await pilot.press("enter", "escape")
            assert app.index == 0
            if cancel:
                await pilot.press(cancel)
            else:
                await pilot.press("enter", "enter")

    asyncio.run(exercise())
    assert app.return_value == (None if cancel else ("Item 10", "42"))


@pytest.mark.parametrize("explicit", [None, "tasks/prd.json"])
def test_workspace(tmp_path, explicit):
    import asyncio

    pytest.importorskip("textual")
    from ai_factory.setup_tui import WorkspaceWizard

    async def run():
        state = SetupSession(tmp_path, plan_setup, pytest.fail)
        state.edit("prd", explicit)
        state.edit("runner-draft", "draft.json")
        app = WorkspaceWizard(state, pytest.fail)
        async with app.run_test(size=(100, 32)) as pilot:
            await pilot.press("enter", "1", "enter")
            if explicit:
                assert app.index == 1 and state.plan is None
            else:
                assert len(app.steps[2].choices) == 2
                await pilot.press("escape")
                folder = tmp_path / "tasks"
                folder.mkdir()
                for name in ("prd_z.json", "prd.json"):
                    (folder / name).write_text("{")
                await pilot.press("1", "enter")
                assert [c.label for c in app.steps[2].choices if c.unavailable] == [
                    "tasks/prd.json",
                    "tasks/prd_z.json",
                ]
                await pilot.press("escape")
            await pilot.press("6", "enter", "1", "enter")
        assert len(state.plan) == 3 and state.choice("runner-draft") is None

    asyncio.run(run())


@pytest.mark.parametrize(
    "count,key,expected",
    [
        ("0", "2", 0),
        ("70", "2", 70),
        ("70", "1", 4),
        ("true", "", 4),
        ("-1", "", 4),
        ("4", "none", None),
    ],
)
def test_agent_settings(tmp_path, monkeypatch, count, key, expected):
    import asyncio
    import json

    pytest.importorskip("textual")
    from ai_factory.setup_tui import WorkspaceWizard

    monkeypatch.setattr(
        "shutil.which",
        lambda name: None if key == "none" or name == "dsh" else "/fake/" + name,
    )
    folder = tmp_path / ".ralph-tui"
    folder.mkdir()
    (folder / "config.toml").write_text(f'agent="claude"\nmaxIterations={count}')
    story = dict(
        id="US-001",
        title="Title",
        description="Description",
        acceptanceCriteria=["Works"],
        priority=1,
        passes=False,
    )
    (tmp_path / "prd.json").write_text(
        json.dumps(
            dict(
                name="Project",
                userStories=[story, dict(story, id="US-002", priority=2)],
            )
        )
    )
    local = tmp_path / ".agents/skills/local/SKILL.md"
    local.parent.mkdir(parents=True)
    local.write_text("local")
    state = SetupSession(tmp_path, plan_setup, pytest.fail)
    state.edit("prd", "prd.json")
    app = WorkspaceWizard(state, lambda session: session.choices.copy())

    async def run():
        async with app.run_test(size=(110, 36)) as pilot:
            await pilot.press("enter", "2", "enter", "enter")
            if key == "none":
                await pilot.press("enter", "enter")
                assert "scout-runner" not in app.selected
                return
            if key:
                await pilot.press(key, "enter")
            await pilot.press("3", "enter")
            assert app.steps[app.index].heading == "Agent"
            await pilot.press("enter", "minus", "enter")
            assert app.steps[app.index].heading == "Iterations"
            await pilot.press("ctrl+a", "ctrl+k", *str(expected), "enter", "enter")
            await pilot.press("1" if key else "6", "enter", "enter")
            for invalid in (".", "../out", ".git", "src src/lib"):
                await pilot.press("ctrl+a", "ctrl+k", *invalid, "enter")
                assert app.steps[app.index].heading == "Editable paths"
            await pilot.press("ctrl+a", "ctrl+k", *"src", "enter", "escape")
            assert app.steps[app.index].heading == "Editable paths"
            await pilot.press("ctrl+a", "ctrl+k", *"src", "enter", *"US-002", "enter")

            for bad in ("", "+ t", "x"):
                await pilot.press(*bad, "enter", "ctrl+a", "ctrl+k")
                assert not app.rows
            await pilot.press(*"+ t missing", "enter", "escape", "enter")
            await pilot.press(*"+ t duplicate", "enter")
            assert len(app.rows) == 1
            await pilot.press("ctrl+a", "ctrl+k", *("t" if key else "defer"), "enter")

    asyncio.run(run())
    if expected is None:
        assert app.return_value["prd"] is None
        return
    if key:
        assert app.return_value["verification"].criteria == dict.fromkeys(
            ["US-001", "US-002"], (("t",),)
        )
    assert app.return_value["provider"] == ("claude" if key == "2" else "codex")
    assert app.return_value["editable"] == dict.fromkeys(["US-001", "US-002"], ("src",))
    assert app.return_value["iterations"] == expected


@pytest.mark.parametrize("conflict", [False, True])
def test_project_skills(tmp_path, conflict):
    import asyncio

    from ai_factory.setup_tui import Step, WorkspaceWizard

    root = tmp_path / "project"
    root.mkdir()
    global_file = tmp_path / ".agents/skills/global/SKILL.md"
    global_file.parent.mkdir(parents=True)
    global_file.write_text("global")
    local = root / ".agents/skills/architecture-review/SKILL.md"
    if conflict:
        local.parent.mkdir(parents=True)
        local.write_text("edited")
    state = SetupSession(root, plan_setup, pytest.fail)
    calls = []
    app = WorkspaceWizard(state, lambda session: calls.append(session.choices.copy()))
    app.root = root
    app.selected = {"scout-runner"}
    app.fast = False
    app.steps = [
        Step("Root", "", ""),
        Step("Start", "", ""),
        Step("Previous", "", ""),
        app.skill_step(),
    ]
    app.answers = ["", "", "", ""]
    app.index = 3

    async def run():
        async with app.run_test(size=(110, 36)) as pilot:
            await pilot.press("2", "enter", "2", "enter")
            assert app.index == 3 and not calls
            assert "Global-only" in app.steps[3].guidance
            if conflict:
                assert app.steps[3].choices[-1].label == "Use local architecture-review"
            await pilot.press("1", "enter")
            if conflict:
                assert not calls and local.read_text() == "edited"
            else:
                await pilot.pause()
                assert "architecture-review" in calls[0]["staged-skills"]
                assert "global" not in calls[0]["skills"]
                assert not (root / ".agents").exists()
            await pilot.press("ctrl+c")

    asyncio.run(run())
    assert not (root / ".evidence-scout").exists()


@pytest.mark.parametrize("action", ["Cancel", "Edit", "Apply", "stale"])
def test_review(tmp_path, action):
    import asyncio

    from ai_factory.setup_all import apply_setup
    from ai_factory.setup_tui import WorkspaceWizard

    async def run():
        state = SetupSession(tmp_path, plan_setup, apply_setup)
        app = WorkspaceWizard(state)
        async with app.run_test(size=(110, 40)) as pilot:
            await pilot.press("enter", "6", "enter", "1", "enter")
            assert state.plan
            target = state.plan["code-scout"]["path"]
            if action == "stale":
                target.mkdir(parents=True)
            await pilot.press(str({"Edit": 1, "Cancel": 2}.get(action, 3)), "enter")
            if action == "Apply":
                assert (target / "config.yaml").exists()
            elif action == "stale":
                assert not list(target.iterdir())
            else:
                assert not list(tmp_path.iterdir())

    asyncio.run(run())


@pytest.mark.parametrize("fail", [False, True, "stale", "partial"])
def test_staged_apply(tmp_path, monkeypatch, fail):
    tmp_path = tmp_path.resolve()
    import asyncio
    import json

    from ai_factory.setup_all import apply_setup
    from ai_factory.setup_tui import WorkspaceWizard

    (tmp_path / "src").mkdir()
    tasks = tmp_path / "tasks"
    tasks.mkdir()
    story = dict(
        id="US-001",
        title="Title",
        description="Description",
        acceptanceCriteria=["Works"],
        priority=1,
        passes=False,
    )
    (tasks / "prd.json").write_text(
        json.dumps(dict(name="Project", userStories=[story]))
    )
    skill = tmp_path / ".agents/skills/local/SKILL.md"

    installs = []

    def bundle(root, *, install=False):
        if install:
            installs.append(root)
        if install:
            if fail is True:
                raise ValueError("injected")
            skill.parent.mkdir(parents=True)
            skill.write_text("local")
            if fail == "partial":
                raise ValueError("partial installation")
        return ("local",), skill.parent.parent

    monkeypatch.setattr("scout_runner.project_skills.project_skills", bundle)
    monkeypatch.setattr("shutil.which", lambda *args: "/fake/codex")
    state = SetupSession(tmp_path, plan_setup, apply_setup)
    app = WorkspaceWizard(state)

    async def run():
        async with app.run_test(size=(110, 40)) as pilot:
            await pilot.press("enter", "2", "enter", "3", "enter", *(["enter"] * 6))
            assert app.steps[app.index].heading == "Editable paths"
            await pilot.press(*"src", "enter", *"+ t pytest", "enter")
            assert not state.errors
            assert state.plan and not skill.exists()
            target = state.plan["scout-runner"]["path"]
            if fail == "stale":
                skill.parent.mkdir(parents=True)
                skill.write_text("edited")
            await pilot.press("3", "enter")
            if fail == "stale":
                assert skill.read_text() == "edited"
                assert not installs
            if fail == "partial":
                assert "local" in str(app.query_one("#hint").render())
            assert (target / "verification.toml").exists() == (not fail)
            assert (target / "runner.toml").exists() == (not fail)
            assert skill.exists() == (fail is not True)

    asyncio.run(run())


def test_default_equivalence(tmp_path):
    import asyncio

    from ai_factory.commands.cli import main
    from ai_factory.setup_all import apply_setup
    from ai_factory.setup_tui import WorkspaceWizard

    root = tmp_path / "wizard"
    other = tmp_path / "cli"
    root.mkdir()
    other.mkdir()

    async def run():
        app = WorkspaceWizard(SetupSession(root, plan_setup, apply_setup))
        async with app.run_test(size=(110, 40)) as pilot:
            await pilot.press("enter", "enter", "2", "enter", "3", "enter")
        assert "factory setup" in app.return_value

    asyncio.run(run())
    assert main(["setup", "--all", "--workspace", str(other), "--json"]) == 0

    def snapshot(folder):
        return {
            path.relative_to(folder): path.read_bytes() if path.is_file() else None
            for path in folder.rglob("*")
            if path.is_file()
        }

    assert snapshot(root) == snapshot(other)
    assert not (root / ".evidence-scout/scout-runner").exists()
    config = root / ".evidence-scout/code-scout/config.yaml"
    stamp = config.stat().st_mtime_ns
    asyncio.run(run())
    assert config.stat().st_mtime_ns == stamp


@pytest.mark.parametrize("runner", [False, True])
def test_cli_launch(tmp_path, monkeypatch, capsys, runner):
    import io
    import sys

    from ai_factory.commands.cli import main as factory
    from ai_factory.setup_tui import WorkspaceWizard
    from scout_runner.commands.cli import main as native

    main = native if runner else factory
    args = [
        "setup",
        "--cwd" if runner else "--workspace",
        str(tmp_path),
        "--prd",
        "a.json",
    ]
    if runner:
        args.append("--tui")
    monkeypatch.setattr(sys, "stdin", None)
    assert main(args)
    assert "TTY" in capsys.readouterr().err
    if runner:
        with pytest.raises(SystemExit):
            main(["setup", "--help"])
    else:
        assert main(["setup", "--help"]) == 0
    monkeypatch.setattr(sys, "stdin", io.StringIO())
    for stream in (sys.stdin, sys.stdout):
        monkeypatch.setattr(stream, "isatty", lambda: True)

    def cancel(app):
        assert app.session.runner_only == runner
        assert app.session.choice("prd") == "a.json"
        assert app.session.choice("workspace") == tmp_path
        raise KeyboardInterrupt

    monkeypatch.setattr(WorkspaceWizard, "run", cancel)
    assert main(args) == 130
    monkeypatch.setitem(sys.modules, "ai_factory.setup_tui", None)
    assert main(args)
    assert "Textual" in capsys.readouterr().err
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("flag", ["--all", "--json", "--runner-draft=x"])
def test_tui_conflicts(flag):
    from ai_factory.commands.cli import main

    assert main(["setup", "--tui", flag])
    assert main(["setup", "--json"])


def test_interrupt_dry_review(tmp_path):
    import asyncio

    from ai_factory.setup_all import apply_setup
    from ai_factory.setup_tui import WorkspaceWizard

    async def run():
        state = SetupSession(tmp_path, plan_setup, apply_setup)
        app = WorkspaceWizard(state, dry_run=True)
        async with app.run_test(size=(110, 40)) as pilot:
            await pilot.press("enter", "6", "enter", "1", "enter")
            step = app.steps[app.index]
            assert step.heading == "Review"
            assert [choice.label for choice in step.choices] == ["Edit", "Cancel"]
            await pilot.press("3", "enter", "ctrl+c")
        assert app.return_value is None
        assert not list(tmp_path.iterdir())

    asyncio.run(run())


def test_review_refuses_changed_factory_file(tmp_path):
    import asyncio

    from ai_factory.setup_all import apply_setup
    from ai_factory.setup_tui import WorkspaceWizard

    intent = tmp_path / ".evidence-scout/factory/intent.json"
    intent.parent.mkdir(parents=True)
    intent.write_text("{}")

    async def run():
        app = WorkspaceWizard(SetupSession(tmp_path, plan_setup, apply_setup))
        async with app.run_test(size=(110, 40)) as pilot:
            await pilot.press("enter", "6", "enter", "1", "enter")
            assert f"Preserve {intent.resolve()}" in app.steps[app.index].guidance.plain
            intent.write_text('{"local": true}')
            await pilot.press("3", "enter")
            assert not (intent.parent.parent / "code-scout").exists()
            assert "changed" in str(app.query_one("#hint").render())
            assert intent.read_text() == '{"local": true}'

    asyncio.run(run())


def test_edit_then_defer_runner_and_apply_only_code_scout(tmp_path):
    import asyncio

    from ai_factory.setup_all import apply_setup
    from ai_factory.setup_tui import WorkspaceWizard

    async def run():
        state = SetupSession(tmp_path, plan_setup, apply_setup)
        app = WorkspaceWizard(state)
        async with app.run_test(size=(110, 40)) as pilot:
            await pilot.press("enter", "1", "enter", "2", "enter")
            assert "factory" in state.plan
            await pilot.press("1", "enter")
            assert state.plan is None
            await pilot.press("3", "enter", "5", "enter", "1", "enter")
            assert list(state.plan) == ["code-scout"]
            assert "Deferred scout-runner" in app.steps[app.index].guidance.plain
            assert not list(tmp_path.iterdir())
            await pilot.press("3", "enter")
        assert "Deferred scout-runner" in app.return_value
        folder = tmp_path / ".evidence-scout"
        assert list(folder.iterdir()) == [folder / "code-scout"]
        assert (folder / "code-scout/config.yaml").is_file()

    asyncio.run(run())
