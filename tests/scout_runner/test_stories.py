import json
from pathlib import Path

import pytest

from scout_runner.commands.cli import main
from scout_runner.stories import parse_plan, read_plan

PLAN = Path(__file__).resolve().parents[4] / "tasks/prd.json"


def test_native_plan():
    plan = read_plan(PLAN)
    first = plan.stories[0]
    assert first.id == "US-001"
    assert first.inherited
    assert first.fields["completionNotes"]
    assert plan.stories[1].id == "US-002"


@pytest.mark.parametrize(
    ("field", "value"),
    [("id", "US-001"), ("passes", "false"), ("priority", True), ("notes", None)],
)
def test_invalid_before_state(tmp_path, monkeypatch, capsys, field, value):
    data = json.loads(PLAN.read_bytes())
    data["userStories"][1][field] = value
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(data))
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as error:
        main(["validate", str(path)])
    assert error.value.code == 2
    assert f"$.userStories[1].{field}" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == [path]


def test_nested_data_and_defaults():
    data = json.loads(PLAN.read_bytes())
    row = data["userStories"][0]
    row.pop("notes", None)
    row.pop("dependsOn", None)
    row["extra"] = [{"key": 1}]
    story = parse_plan(json.dumps(data).encode()).stories[0]
    assert story.notes == ""
    assert story.depends_on == ()
    assert story.fields["extra"][0]["key"] == 1
    with pytest.raises(TypeError):
        story.fields["extra"][0]["key"] = 2
    with pytest.raises(ValueError) as error:
        parse_plan(json.dumps(data).replace('"key": 1', '"key": 1, "key": 2').encode())
    assert "$.userStories[0].extra[0].key" in str(error.value)


def _plan(*rows):
    template = json.loads(PLAN.read_bytes())["userStories"][0]
    stories = [
        dict(template, id=name, priority=priority, dependsOn=parents, passes=done)
        for name, priority, parents, done in rows
    ]
    return parse_plan(json.dumps({"name": "run", "userStories": stories}).encode())


def test_ready():
    plan = _plan(
        ("child", 1, ["parent"], False),
        ("parent", 5, ["old"], False),
        ("old", 2, [], True),
        ("z", 6, [], False),
        ("a", 6, [], False),
    )
    assert [s.id for s in plan.ready(frozenset(), frozenset())] == ["parent", "z", "a"]
    assert [s.id for s in plan.ready(frozenset(), frozenset({"parent"}))] == ["z", "a"]
    accepted = frozenset({"old", "parent"})
    assert plan.ready(accepted, frozenset())[0].id == "child"
    assert plan.verified_count(accepted) == 1


@pytest.mark.parametrize("parent", ["missing", "a", "b"])
def test_invalid_edge(parent):
    with pytest.raises(ValueError, match=r"userStories\[\d\].dependsOn\[0\]"):
        _plan(("a", 1, [parent], False), ("b", 2, ["a"], True))
