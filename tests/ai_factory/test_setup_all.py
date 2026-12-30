from pathlib import Path

import pytest

from ai_factory.setup_all import plan_setup
from code_scout.workspace.config import WorkspaceConfig, load_workspace_config
from scout_core.storage import ROOT


@pytest.fixture(autouse=True)
def isolate(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("OPENAI_API_KEY", "secret-value")
    yield
    assert not (tmp_path / "home").exists()


def test_fresh(tmp_path):
    plan = plan_setup(tmp_path)
    assert not list(tmp_path.iterdir())
    assert "secret-value" not in repr(plan)
    assert plan["review-scout"]["defaults"] == dict(
        mode="deterministic", llm=False, allow_remote=False
    )
    other = tmp_path / "validation"
    config = other / ROOT / "code-scout" / "config.yaml"
    config.parent.mkdir(parents=True)
    config.write_text(plan["code-scout"]["content"])
    assert load_workspace_config(other) == WorkspaceConfig()


def test_partial(tmp_path):
    folder = tmp_path / ROOT / "factory"
    folder.mkdir(parents=True)
    for name in ("intent.json", "architecture", "skills.selection.json"):
        (folder / name).write_text("secret-value")
    plan = plan_setup(tmp_path)
    assert len(plan["factory"]["preserve"]) == 3
    assert "secret-value" not in repr(plan)
    assert list(folder.parent.iterdir()) == [folder]


def test_config(tmp_path):
    code = plan_setup(tmp_path)["code-scout"]
    code["path"].mkdir(parents=True)
    for content, source in [
        (code["content"].replace("Workspace", "secret-value"), "persisted"),
        ("invalid: [secret-value", "invalid"),
    ]:
        code["config"].write_text(content)
        result = plan_setup(tmp_path)["code-scout"]
        assert result["source"] == source
        assert "secret-value" not in repr(result)
        assert code["config"].read_text() == content


@pytest.mark.parametrize("tool", ["factory", "code-scout"])
def test_legacy(tmp_path, tool):
    legacy = tmp_path / f".{tool}"
    legacy.mkdir()
    (legacy / "intent.json").touch()
    result = plan_setup(tmp_path)[tool]
    assert result["path"] == legacy and result["diagnostics"]
    assert not result["actions"]
    (tmp_path / ROOT / tool).mkdir(parents=True)
    assert plan_setup(tmp_path)[tool]["source"] == "invalid"


@pytest.fixture
def runner_input(tmp_path):
    from scout_runner.stories import Plan, Story

    root = tmp_path / "project"
    (root / "repo/src").mkdir(parents=True)
    skill = root / ".agents/skills/local/SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("Local skill")
    story = Story("US-001", "Title", "Description", ("Works",), 1, False, "", (), {})
    plan = Plan("Project", (story,), {}, "hash")
    data = dict(
        schemaVersion=1,
        provider="codex",
        iterations=2,
        repository="repo",
        skills=["local"],
        editable={"US-001": ["repo/src/file.py"]},
        checks={"test": ["pytest", "-q"]},
        criteria={"US-001": [["test"]]},
    )
    return root, plan, data


def test_runner_input(runner_input, tmp_path):
    import json
    import shutil

    from scout_runner.coverage import bind_coverage, selected_profile
    from scout_runner.policy import read_policy
    from scout_runner.setup import load_setup_draft, render_policy, render_verification

    root, plan, data = runner_input
    (root / "input.json").write_text(json.dumps(data))
    sandbox = tmp_path / "validation"
    shutil.copytree(root, sandbox)
    draft = load_setup_draft(root, plan, "input.json")
    assert draft.workers == 1 and draft.timeout_seconds == 1200
    folder = sandbox / ROOT / "scout-runner"
    folder.mkdir(parents=True)
    (folder / "verification.toml").write_text(render_verification(draft))
    config = folder / "runner.toml"
    config.write_text(render_policy(draft))
    policy = read_policy(sandbox, config.relative_to(sandbox))
    bind_coverage(plan, policy, selected_profile(policy))
    assert not (root / ROOT).exists()


@pytest.mark.parametrize(
    "change",
    [
        {"schemaVersion": True},
        {"workers": 2},
        {"repository": "../repo"},
        {"editable": {"US-001": ["repo/../outside"]}},
        {"editable": {"other": ["repo/src"]}},
        {"checks": {}},
        {"checks": {"test": []}},
        {"checks": {"test": "pytest"}},
        {"criteria": {"US-001": [[]]}},
        {"criteria": {"US-001": [["missing"]]}},
        {"criteria": {"US-001": [["test", "test"]]}},
        {"criteria": {"US-001": []}},
        {"skills": ["local", "local"]},
    ],
)
def test_invalid_runner_input(runner_input, change):
    import json

    from scout_runner.setup import load_setup_draft

    root, plan, data = runner_input
    (root / "input.json").write_text(json.dumps(data | change))
    with pytest.raises(ValueError):
        load_setup_draft(root, plan, "input.json")
    assert not (root / ROOT).exists()


def test_explicit_runner_file(runner_input):
    from scout_runner.setup import load_setup_draft

    root, plan, _ = runner_input
    (root / "input.json").write_text('{"checks":{"a":[],"a":[]}}')
    with pytest.raises(ValueError, match="Duplicate"):
        load_setup_draft(root, plan, "input.json")
    for file in ("../input.json", root / "input.json"):
        with pytest.raises(ValueError, match="relative"):
            load_setup_draft(root, plan, file)


def test_runner_preview(runner_input, monkeypatch):
    import json

    monkeypatch.setattr("shutil.which", lambda name: "/fake/codex")
    monkeypatch.setattr("scout_runner.wizard.prompt", lambda *args: pytest.fail())
    monkeypatch.setattr("subprocess.Popen", lambda *args, **kwargs: pytest.fail())
    root, _, data = runner_input
    tasks = root / "tasks"
    tasks.mkdir()
    story = dict(
        id="US-001",
        title="Title",
        description="Description",
        acceptanceCriteria=["Works"],
        priority=1,
        passes=False,
    )
    (tasks / "prd-2.json").write_text(
        json.dumps(dict(name="Project", userStories=[story]))
    )
    assert "prd" in plan_setup(root)["scout-runner"]["missing"]
    (tasks / "prd-2.json").rename(tasks / "prd.json")
    assert "editable" in plan_setup(root)["scout-runner"]["missing"]
    (root / "input.json").write_text(json.dumps(data))
    result = plan_setup(root, draft="input.json")["scout-runner"]
    assert result["status"] == "ready"
    assert not result["path"].exists()
    import ai_factory.setup_all as setup

    exclusive = setup._exclusive

    def fail(fd, name):
        if name == "verification.toml":
            raise OSError
        return exclusive(fd, name)

    with monkeypatch.context() as patch:
        patch.setattr(setup, "_exclusive", fail)
        with pytest.raises(OSError):
            setup.apply_setup(
                root, ["scout-runner"], plan_setup(root, draft="input.json")
            )
    assert not list(result["path"].iterdir())
    setup.apply_setup(root, ["scout-runner"], plan_setup(root, draft="input.json"))
    for name in result["content"]:
        assert (result["path"] / name).read_text() == result["content"][name]
        (result["path"] / name).unlink()
    result["path"].rmdir()
    fallback = root / "runner.toml"
    fallback.write_text(result["content"]["runner.toml"])
    partial = plan_setup(root)["scout-runner"]
    assert partial["status"] == "needs_configuration" and "content" not in partial
    result["path"].mkdir(parents=True)
    (result["path"] / "verification.toml").write_text(
        result["content"]["verification.toml"]
    )
    assert plan_setup(root)["scout-runner"]["status"] == "ready"
    assert fallback.read_text() == result["content"]["runner.toml"]


def test_blank_runner(tmp_path):
    result = plan_setup(tmp_path)["scout-runner"]
    assert "skills" in result["missing"] and str(tmp_path) in repr(
        result["diagnostics"]
    )
    (tmp_path / "bad.json").write_text("{}")
    assert plan_setup(tmp_path, prd="bad.json")["scout-runner"]["source"] == "invalid"


def test_apply(tmp_path):
    from ai_factory.setup_all import apply_setup

    plan = plan_setup(tmp_path)
    tools = ["code-scout"]
    config = plan["code-scout"]["config"]
    apply_setup(tmp_path, tools, plan, dry_run=True)
    assert not list(tmp_path.iterdir())
    apply_setup(tmp_path, tools, plan)
    stamp = config.stat().st_mtime_ns
    apply_setup(tmp_path, tools, plan_setup(tmp_path))
    assert config.stat().st_mtime_ns == stamp
    assert list(config.parent.parent.iterdir()) == [config.parent]
    config.unlink()
    fresh = plan_setup(tmp_path)
    config.symlink_to(tmp_path / "missing")
    with pytest.raises(ValueError):
        apply_setup(tmp_path, ["factory", *tools], fresh)
    assert not fresh["factory"]["path"].exists()


def test_cli_all(tmp_path, monkeypatch, capsys):
    import json

    from ai_factory.commands.cli import main

    monkeypatch.chdir(tmp_path)
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    root = tmp_path / "project"
    root.mkdir()
    args = ["setup", "--all", "--workspace", str(root), "--json"]
    assert main(["setup", "--runner-draft", "draft"]) == 64
    capsys.readouterr()
    assert main(args + ["--prd", "missing"]) == 1
    capsys.readouterr()
    assert main(args + ["--dry-run"]) == 0
    preview = json.loads(capsys.readouterr().out)["tools"]
    assert not list(root.iterdir())
    assert main(args) == 0
    rows = json.loads(capsys.readouterr().out)["tools"]
    assert rows == preview
    assert next(row for row in rows if row["tool"] == "scout-runner")["status"] == "needs_configuration"
    assert load_workspace_config(root) == WorkspaceConfig()
    assert not list((root / ROOT / "scout-runner").iterdir())
    assert len({row["tool"] for row in rows}) == 4
    assert all(Path(row["path"]).is_dir() for row in rows)
    stamps = {p: p.stat().st_mtime_ns for p in root.rglob("*")}
    assert main(args) == 0
    assert stamps == {p: p.stat().st_mtime_ns for p in root.rglob("*")}
    assert not home.exists()

def test_configured_cli(runner_input, monkeypatch, capsys):
    import json

    from ai_factory.commands.cli import main
    from scout_runner.coverage import bind_coverage, selected_profile
    from scout_runner.policy import read_policy

    root, plan, data = runner_input
    monkeypatch.setattr("shutil.which", lambda name: "/fake/codex")
    monkeypatch.setattr("subprocess.Popen", lambda *args, **kwargs: pytest.fail())
    monkeypatch.setattr("builtins.input", lambda *args: pytest.fail())
    story = dict(id="US-001", title="Title", description="Description",
                 acceptanceCriteria=["Works"], priority=1, passes=False)
    (root / "prd.json").write_text(json.dumps(dict(name="Project", userStories=[story])))
    args = ["setup", "--all", "--workspace", str(root), "--prd", "prd.json", "--json"]

    def apply():
        assert main(args) == 0
        rows = json.loads(capsys.readouterr().out)["tools"]
        return next(row["status"] for row in rows if row["tool"] == "scout-runner")

    assert apply() == "needs_configuration"
    assert not list((root / ROOT / "scout-runner").iterdir())
    assert not (root / "runner.toml").exists()
    config = root / ROOT / "code-scout/config.yaml"
    config.write_text(config.read_text().replace("1048576", "8192"))
    (root / "notes").write_text("keep")
    (root / "input.json").write_text(json.dumps(data))
    args.extend(["--runner-draft", "input.json"])
    assert apply() == "ready"
    policy = read_policy(root, Path(ROOT) / "scout-runner/runner.toml")
    bind_coverage(plan, policy, selected_profile(policy))
    assert load_workspace_config(root).source_retention.max_bytes == 8192
    assert (root / "notes").read_text() == "keep"
    for tool, item in plan_setup(root, prd="prd.json").items():
        assert item["path"] == root / ROOT / tool
        assert item["source"] != "invalid"
