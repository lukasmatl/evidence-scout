import json

from ai_factory.equip.evaluate import Target
from ai_factory.evaluation.models import (
    CheckOutcome,
    Execution,
    Finding,
    Identity,
    Probe,
    RunSummary,
    Snapshot,
    TargetResult,
)


def test_identity(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    document = tmp_path / "SKILL.md"
    document.write_text("before")
    identity = Identity("skills/demo", "demo", "project")
    before = Snapshot(identity, "first", 1)
    document.write_text("after")
    after = Snapshot(Identity("skills/demo", "demo", "project"), "second", 1)
    assert before.identity == after.identity
    assert (
        len(
            {
                identity,
                Identity("skills/demo", "demo", "bundled"),
                Identity("skills/demo", "demo", "external"),
            }
        )
        == 3
    )


def test_summary(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    target = Target(
        "external-123", "demo", "external", tmp_path, {"secret": (b"private", 420)}
    )
    complete = TargetResult(
        target,
        Probe("skillevaluator", "1.5.0"),
        Execution("complete"),
        "warn",
        (CheckOutcome("scan", True),),
        (Finding("rule", "Medium", "medium", "Review", "abc", "SKILL.md"),),
    )
    failed = TargetResult(
        target, Probe("skillevaluator"), Execution("failed", "timeout"), "incomplete"
    )
    data = json.dumps(RunSummary("run", (complete, failed)).to_dict())
    assert all(
        value not in data for value in (str(tmp_path), "secret", "private", "score")
    )
    good, bad = json.loads(data)["targets"]
    assert good["schemaVersion"] == good["tier"] == 1
    assert good["coverage"] == {"required": 1, "completed": 1}
    assert good["findings"][0]["line"] is None
    assert good["installationAllowed"] is True
    assert bad["execution"] == "failed"
    assert bad["failureKind"] == "timeout"
    assert bad["installationAllowed"] is False
    assert bad["coverage"] == {"required": None, "completed": None}
    assert bad["evaluator"]["version"] is None
