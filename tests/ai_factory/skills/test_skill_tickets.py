import json
import subprocess
import sys
from pathlib import Path

import pytest

from ai_factory.skills.skill_tickets import export_tickets, preview_tickets

from .test_skill_artifacts import CRITERION, artifact


def seed(root):
    for identifier in ("AC-1", "AC-2"):
        artifact(root, identifier, "criterion", CRITERION)
    artifact(
        root,
        "SPEC-1",
        "specification",
        {
            "title": "Label fixture",
            "requirements": [
                {
                    "id": "REQ-1",
                    "actor": "reader",
                    "behavior": "Read label",
                    "outcome": "Find text",
                    "non_goals": ["Writing"],
                    "constraints": ["Local"],
                    "examples": ["Label"],
                    "criteria": ["AC-1", "AC-2"],
                }
            ],
        },
    )
    plan = root / "plan.json"
    plan.write_text(
        json.dumps(
            {
                "spec": ["r1/SPEC-1.json"],
                "criteria": [["r1/AC-2.json"], ["r1/AC-1.json"]],
                "stories": [
                    {
                        "id": "US-1",
                        "title": "Read",
                        "description": "Read labels",
                        "criteria": ["AC-1"],
                        "dependsOn": [],
                    },
                    {
                        "id": "US-2",
                        "title": "Check",
                        "description": "Check labels",
                        "criteria": ["AC-2"],
                        "dependsOn": ["US-1"],
                    },
                ],
            }
        )
    )
    return plan


def run(*args):
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "ai_factory.skills.skill_tools",
            "export-tickets",
            *map(str, args),
        ],
        capture_output=True,
        check=False,
    )


def test_reviewed_export(tmp_path):
    plan = seed(tmp_path)
    golden = json.loads(
        (
            Path(__file__).parents[1] / "fixtures/baseline/tickets-normalized.json"
        ).read_text()
    )
    result = run(plan)
    assert result.returncode == 0, result.stderr
    preview = json.loads(result.stdout)
    assert preview == golden["preview"]
    approval = tmp_path / "approval.json"
    output = tmp_path / "output"
    approval.write_text(
        json.dumps({"decision": "approve", "actor": "fixture", "digest": "bad"})
    )
    result = run(plan, "--approval", approval, "--output", output)
    assert result.returncode == 1 and not result.stdout
    assert b"Export approval mismatch" in result.stderr
    assert not output.exists()
    approval.write_text(json.dumps(golden["approval"]))
    result = run(plan, "--approval", approval, "--output", output)
    assert result.returncode == 0 and not result.stdout
    images = {file.name: file.read_text() for file in output.iterdir()}
    assert images == json.loads(
        (
            Path(__file__).parents[1] / "fixtures/baseline/tickets-images.json"
        ).read_text()
    )
    result = run(plan, "--approval", approval, "--output", output)
    assert result.returncode == 1 and not result.stdout
    assert b"inspect" in result.stderr
    assert images == {file.name: file.read_text() for file in output.iterdir()}


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        ("duplicate", "Duplicate or unknown assignment"),
        ("duplicate-history", "Duplicate identifier"),
        ("dangling", "Dangling dependency"),
        ("cycle", "Cyclic dependency"),
        ("unassigned", "Unassigned spec criterion"),
    ],
)
def test_invalid_plan(tmp_path, mutation, message):
    plan = seed(tmp_path)
    data = json.loads(plan.read_text())
    if mutation == "duplicate":
        data["stories"][1]["criteria"] = ["AC-1"]
    elif mutation == "duplicate-history":
        data["criteria"].append(data["criteria"][0])
    elif mutation == "dangling":
        data["stories"][1]["dependsOn"] = ["US-9"]
    elif mutation == "cycle":
        data["stories"][0]["dependsOn"] = ["US-2"]
    else:
        data["stories"].pop()
    plan.write_text(json.dumps(data))
    with pytest.raises(ValueError, match=message):
        preview_tickets(plan)


def test_caught_write_failure(tmp_path, monkeypatch):
    import os

    plan = seed(tmp_path)
    approval = tmp_path / "approval.json"
    approval.write_text(
        json.dumps(
            {
                "decision": "approve",
                "actor": "fixture",
                "digest": preview_tickets(plan)["digest"],
            }
        )
    )
    original = os.open

    def fail(path, *args, **kwargs):
        if path == "prd.json":
            raise OSError("injected failure")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(os, "open", fail)
    output = tmp_path / "output"
    with pytest.raises(ValueError, match="Export failed"):
        export_tickets(plan, approval, output)
    assert not output.exists()

    def ambiguous(path, *args, **kwargs):
        if path == "prd.json":
            (output / "owner.txt").write_text("preserve")
            raise OSError("injected ambiguous failure")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(os, "open", ambiguous)
    with pytest.raises(ValueError, match="inspect output"):
        export_tickets(plan, approval, output)
    assert (output / "owner.txt").read_text() == "preserve"
    assert (output / "criterion-map.json").exists()
    with pytest.raises(ValueError, match="already occupied; inspect"):
        export_tickets(plan, approval, output)
