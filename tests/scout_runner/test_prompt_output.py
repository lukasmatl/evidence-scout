import json
import sqlite3
from types import SimpleNamespace

import pytest

from scout_runner.execution.supervisor import Observation
from scout_runner.prompt import instructions, load_template, render_template
from scout_runner.providers.display import transcript
from scout_runner.storage.activity import Activity


def test_template(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    story = SimpleNamespace(
        id="B",
        title="{{notes}}",
        description="Build",
        notes="",
        depends_on=["A"],
        acceptance_criteria=["Tests pass"],
    )
    plan = SimpleNamespace(
        name="Project",
        fields={"description": "Context"},
        stories=[SimpleNamespace(id="A", title="Prepare", inherited=False)],
    )
    prompt = instructions(
        story,
        SimpleNamespace(criteria=[["pytest"]]),
        load_template(tmp_path),
        plan,
        {"A"},
    )
    for expected in (
        "Project",
        "Context",
        "B - {{notes}}",
        "Tests pass [gates: pytest]",
        "Prerequisites**: A",
        "Prepare (accepted)",
        "Stop Condition",
    ):
        assert expected in prompt
    assert "### Notes" not in prompt
    for folder in (".config", ".evidence-scout"):
        path = tmp_path / folder / "scout-runner/templates/json.hbs"
        path.parent.mkdir(parents=True)
        path.write_text(folder)
        assert load_template(tmp_path) == folder
    with pytest.raises(ValueError):
        render_template("{{missing}}", {})


def test_transcript():
    def lines(**item):
        return list(transcript({"item": item}, Observation.PROGRESS))

    assert lines(
        type="command_execution",
        command="pytest",
        aggregated_output="ok\n",
        exit_code=0,
    ) == ["$ pytest", "ok", "Exit 0"]
    assert lines(type="file_change", changes=[{"path": "app.py", "kind": "add"}]) == [
        "add app.py"
    ]
    assert lines(type="agent_message", text="Done") == ["Done"]
    assert lines(type="reasoning", text="hidden") == []
    assert lines(type="unknown") == []
    record = {
        "type": "assistant",
        "message": {
            "content": [
                {"type": "tool_use", "name": "Read", "input": {"file_path": "app.py"}}
            ]
        },
    }
    assert list(transcript(record, Observation.PROGRESS)) == ["Read app.py"]


def test_prompt_and_latest_output(tmp_path, monkeypatch):
    monkeypatch.setenv("SERVICE_TOKEN", "private-value")
    with sqlite3.connect(tmp_path / "activity.db") as db:
        db.execute("CREATE TABLE runs(generation INTEGER)")
        db.execute("INSERT INTO runs VALUES(1)")
        db.commit()
        activity = Activity(SimpleNamespace(_db=db, generation=1))
        activity.begin("demo")
        packet = json.dumps(
            {"instructions": "é" * 5000 + "private-value END"}, ensure_ascii=False
        )
        activity.stream("prompt")(packet.encode())
        display = activity.stream("provider")
        for i in range(300):
            display(str(i).encode())
        activity.publish()
        display(b"Finished!")
        activity.publish()
        (prompt,) = db.execute(
            "SELECT fragment FROM fragments WHERE stream='prompt'"
        ).fetchone()
        assert prompt == packet.replace("private-value", "[REDACTED]")
        rows = db.execute(
            "SELECT fragment FROM fragments WHERE stream='provider' ORDER BY sequence"
        ).fetchall()
        assert len(rows) == 256 and rows[-1] == ("Finished!",)
