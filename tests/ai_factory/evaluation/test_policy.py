from itertools import permutations

import pytest

from ai_factory.equip.evaluation_policy import aggregate, decide_target
from ai_factory.evaluation.models import (
    CheckOutcome,
    Execution,
    Finding,
    Identity,
    Probe,
)
from ai_factory.evaluation.normalize import Coverage


def evaluate(verdict="passed", severity=None, covered=True, failure=None):
    checks = (CheckOutcome("scan", covered),)
    findings = (Finding(None, severity, severity, None, "digest"),) if severity else ()
    return decide_target(
        Identity("demo", "demo", "project"),
        Probe("tool"),
        Execution("failed", failure) if failure else Execution("complete"),
        Coverage(verdict, checks, (), None, verdict == "failed"),
        findings,
    )


@pytest.mark.parametrize(
    "args, expected",
    [
        ((), "pass"),
        (("passed", "medium"), "warn"),
        (("failed", None, False), "block"),
        ((None, "high", False), "block"),
        (("passed", "critical", False, "timeout"), "block"),
        (("unknown",), "incomplete"),
        (("passed", "unclassified"), "incomplete"),
        (("passed", "low", False), "incomplete"),
        (("passed", None, True, "timeout"), "incomplete"),
    ],
)
def test_policy(args, expected):
    result = evaluate(*args)
    assert result.decision == expected
    assert result.to_dict()["installationAllowed"] == (expected in ("pass", "warn"))
    assert bool(result.reasons) == (expected != "pass")
    if len(args) == 4:
        assert result.to_dict()["failureKind"] == "timeout"


def test_priority():
    with pytest.raises(ValueError):
        aggregate([])
    targets = [
        evaluate("failed"),
        evaluate(None),
        evaluate("passed", "low"),
        evaluate(),
    ]
    while targets:
        for order in permutations(targets):
            assert aggregate(order) == targets[0].decision
        targets.pop(0)
