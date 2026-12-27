import json

import pytest

from ai_factory.commands.cli import main
from ai_factory.equip.resolve import resolve
from ai_factory.equip.selection import proposal


def run(rows, include=("a",), exclude=(), installed=(), tools=None):
    choices = proposal(
        {}, dict(include=list(include), exclude=list(exclude)), rows, "demo"
    )
    return resolve(choices, rows, installed, tools or {})


def requires(name):
    return {"relationships": {"requires": [name]}}


def test_mandatory():
    rows = {"a": requires("b"), "b": {}}
    errors, result = run(rows)
    assert errors[0]["exitCode"] == 3
    assert result["reviewRequired"] == ["b"]
    assert run(rows, exclude=["b"])[0][0]["code"] == "excluded-required-dependency"
    rows["b"] = requires("a")
    assert run(rows)[0][0]["code"] == "mandatory-cycle"


def test_providers():
    provider = {"capabilities": ["x"]}
    rows = {
        "a": {"prerequisites": {"required": ["x"]}},
        "b": provider,
        "c": dict(provider, **requires("d")),
        "d": {},
    }
    tool = {"cli": {"state": "qualified", "capabilities": ["x"]}}
    assert run(rows)[1]["providers"][0]["provider"] == "b"
    assert run(rows, tools=tool)[1]["providers"][0]["provider"] == "tool:cli"
    assert run(rows, ("a", "c"), tools=tool)[1]["providers"][0]["provider"] == "c"
    installed = [dict(id="b", scope="global", compatible=True, shadowed=False)]
    errors, result = run(rows, ("a", "c"), installed=installed)
    assert result["providers"][0]["provider"] == "b"
    assert result["duplicates"] == {"x": ["b", "c"]}
    rows["b"] = dict(provider, relationships={"conflicts": ["a"]})
    assert run(rows)[1]["providers"][0]["provider"] == "c"
    assert run(rows, exclude=["c"])[0][0]["code"] == "blocked-capability"


@pytest.mark.parametrize("saved", [True, False])
def test_resolve(tmp_path, monkeypatch, capsys, saved):
    monkeypatch.setenv("HOME", str(tmp_path))
    args = ["equip", "resolve", "--workspace", str(tmp_path), "--json"]
    if saved:
        parent = tmp_path / ".factory"
        parent.mkdir()
        (parent / "skills.selection.json").write_text('{"include":["factory-review"]}')
    else:
        args.extend(["--include", "factory-review"])
    assert main(args) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["resolution"]["skills"] == ["factory-review"]
    assert report["writeSet"] == []


def test_pinned_dependencies(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(tmp_path))
    args = [
        "equip",
        "resolve",
        "--workspace",
        str(tmp_path),
        "--json",
        "--include",
        "factory-story",
    ]
    assert main(args) == 2
    report = json.loads(capsys.readouterr().out)
    issue = report["diagnostics"][0]
    assert issue["code"] == "blocked-capability"
    assert issue["dependency"] == "verification.approved-packet"
    assert "factory-review" in report["resolution"]["reviewRequired"]
    assert main(args + ["--exclude", "factory-review"]) == 2
    report = json.loads(capsys.readouterr().out)
    assert report["diagnostics"][0]["code"] == "excluded-required-dependency"
    assert not list(tmp_path.iterdir())


def test_conflicting_providers_are_order_independent():
    rows = {
        "a": {"prerequisites": {"required": ["x"]}},
        "b": {"capabilities": ["x"], "relationships": {"conflicts": ["a"]}},
        "c": {"capabilities": ["x"], "platforms": ["unavailable"]},
        "d": {"capabilities": ["x"]},
    }
    expected = run(rows)
    assert expected == run(dict(reversed(rows.items())))
    assert expected[1]["providers"][0]["provider"] == "d"
    assert expected[1]["skills"] == ["a", "d"]


def test_required_tool_and_unmanaged_target():
    rows = {"a": {"prerequisites": {"required": ["tool.cli"]}}}
    assert run(rows)[0][0]["code"] == "missing-tool"
    assert not run(rows, tools={"cli": {"state": "qualified", "version": "1"}})[0]
    target = dict(id="a", compatible=False, shadowed=False, scope="project")
    assert run(rows, installed=[target])[0][0]["code"] == (
        "incompatible-or-unmanaged-installation"
    )
