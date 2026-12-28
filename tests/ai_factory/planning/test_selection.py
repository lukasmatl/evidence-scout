import json

import pytest

from ai_factory.commands.cli import main


def test_select(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    factory = tmp_path / ".factory"
    factory.mkdir()
    saved = factory / "skills.selection.json"
    original = '{"exclude":["bakeoff"]}'
    saved.write_text(original)
    args = [
        "equip",
        "select",
        "--workspace",
        str(tmp_path),
        "--json",
        "--include",
        "factory-review",
        "--reuse",
        "architecture-review",
        "--defer",
        "accessibility-review=Player release",
        "--scope",
        "global",
    ]
    assert main(args) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["writeSet"] == []
    assert report["selection"] == dict(
        schemaVersion=1,
        workspaceId=tmp_path.name,
        profiles=[],
        include=["factory-review"],
        reuse=["architecture-review"],
        exclude=["bakeoff"],
        defer={"accessibility-review": {"until": "Player release"}},
        settings={"scope": "global", "agent": "codex"},
    )
    assert saved.read_text() == original
    assert set(tmp_path.rglob("*")) == {factory, saved}
    assert main(args + ["--include", "bakeoff"]) == 2
    assert saved.read_text() == original


@pytest.mark.parametrize(
    "option",
    [
        ["--reuse", "factory-review"],
        ["--defer", "factory-review=later"],
        ["--defer", "bakeoff"],
        ["--include", "missing-skill"],
        ["--scope", "local"],
    ],
)
def test_invalid_selection(tmp_path, monkeypatch, option):
    monkeypatch.setenv("HOME", str(tmp_path))
    args = [
        "equip",
        "select",
        "--workspace",
        str(tmp_path),
        "--include",
        "factory-review",
    ]
    assert main(args + option) == 2
    assert not list(tmp_path.iterdir())


def test_design_proposal(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(tmp_path))
    saved = tmp_path / ".factory" / "skills.selection.json"
    saved.parent.mkdir()
    original = '{"exclude":["bakeoff"]}'
    saved.write_text(original)
    scope = ["--workspace", str(tmp_path), "--json"]
    intent = ["--goal", "verification", "--agent", "codex"]
    for command in (["recommend"], ["explain", "factory-review"]):
        assert main(["equip", *command, *scope, *intent]) == 0
        assert json.loads(capsys.readouterr().out)["recommendations"]
    proposal = ["equip", "select", *scope, "--include", "factory-review"]
    assert main(proposal + ["--include", "bakeoff"]) == 2
    capsys.readouterr()
    assert main(proposal) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["selection"]["include"] == ["factory-review"]
    assert report["selection"]["exclude"] == ["bakeoff"]
    assert report["writeSet"] == []
    assert saved.read_text() == original


def test_profile_overlap_and_overrides():
    from ai_factory.equip.resolve import compose

    providers = {
        "a": {"capabilities": ["verification.integration"]},
        "b": {"capabilities": ["verification.integration", "verification.acceptance"]},
    }
    choices = dict(
        profiles=["verification", "maintenance"],
        include=[],
        reuse=[],
        exclude=[],
        defer={},
    )
    assert compose(choices, providers) == (
        ["b"],
        ["evidence.handoff", "evidence.impact-analysis", "quality.code-review"],
    )
    choices.update(include=["a"], exclude=["b"])
    names, unmet = compose(choices, providers)
    assert names == ["a"]
    assert "verification.acceptance" in unmet
    choices.update(include=[], reuse=["a"])
    assert compose(choices, providers) == ([], unmet)


def test_save(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(tmp_path))
    args = ["equip", "resolve", "--workspace", str(tmp_path), "--json", "--save"]
    assert main(args + ["--include", "factory-review", "--exclude", "bakeoff"]) == 0
    report = json.loads(capsys.readouterr().out)
    for key in ("selection", "lock"):
        path = tmp_path / ".evidence-scout/factory" / f"skills.{key}.json"
        assert json.loads(path.read_bytes()) == report[key]
    monkeypatch.chdir(tmp_path.parent)
    assert main(args) == 0
    again = json.loads(capsys.readouterr().out)
    assert again["writeSet"] == []
    assert again["lock"] == report["lock"]
    assert again["selection"]["exclude"] == ["bakeoff"]
    scope = args[2:-1]
    assert main(["equip", "status", *scope]) == 0
    assert not json.loads(capsys.readouterr().out)["changed"]
    saved = tmp_path / ".evidence-scout/factory" / "skills.selection.json"
    choices = report["selection"].copy()
    choices["include"] = []
    saved.write_text(json.dumps(choices))
    assert main(["equip", "reassess", *scope]) == 0
    review = json.loads(capsys.readouterr().out)
    assert review["drift"]["removed"] == ["factory-review"]
    assert review["selection"]["exclude"] == ["bakeoff"]
    assert review["writeSet"] == []
    saved.write_bytes(original_bytes := json.dumps(report["selection"]).encode())
    (saved.parent / "intent.json").write_text(
        '{"version":1,"objectives":["verification.new"]}'
    )
    assert main(["equip", "reassess", *scope]) == 0
    review = json.loads(capsys.readouterr().out)
    assert "verification.new" in review["unmetCapabilities"]
    assert saved.read_bytes() == original_bytes


@pytest.mark.parametrize("answer", ["n", "y", "json"])
def test_terminal_selection(tmp_path, monkeypatch, capsys, answer):
    import sys

    monkeypatch.setenv("HOME", str(tmp_path))
    args = ["equip", "select", "--workspace", str(tmp_path), "--interactive"]
    if answer == "json":
        args += ["--json"]
    else:
        for stream in (sys.stdin, sys.stderr):
            monkeypatch.setattr(stream, "isatty", lambda: True)
        keys = iter(["include factory-review", answer])
        monkeypatch.setattr("builtins.input", lambda: next(keys))
    result = main(args)
    output = capsys.readouterr().out
    assert not list(tmp_path.iterdir())
    if answer == "json":
        assert json.loads(output)["selection"]["include"] == []
    elif answer == "y":
        assert "factory-review" in output
    assert bool(result) == (answer == "n")


def test_save_rejects_linked_parent(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (workspace / ".evidence-scout").symlink_to(outside)
    monkeypatch.chdir(tmp_path)
    assert main(["equip", "resolve", "--workspace", str(workspace), "--json", "--save"])
    assert not list(outside.iterdir())


@pytest.mark.parametrize("custom", [False, True])
def test_architecture_roundtrip(tmp_path, monkeypatch, custom):
    workspace = tmp_path / "repo"
    workspace.mkdir()
    (workspace / "example.py").write_text("pass")
    args = ["architecture", "generate", "--workspace", str(workspace)]
    assert main(args + (["--out", "models"] if custom else [])) == 0
    monkeypatch.chdir(tmp_path)
    render = [
        "architecture",
        "render",
        "--workspace",
        str(workspace),
        "--format",
        "svg",
    ]
    if custom:
        render.extend(["--input", "models/architecture.json", "--out", "view.svg"])
    assert main(render) == 0
    output = (
        "view.svg"
        if custom
        else ".evidence-scout/factory/architecture/architecture.svg"
    )
    assert "example.py" in (workspace / output).read_text()
    assert main(render) != 0
