from dataclasses import asdict

import pytest

from review_scout.commands.contracts import validate
from review_scout.findings.observations import review_git, review_run
from review_scout.planning.bundles import plan_git
from review_scout.planning.impact import inspect_impact

from ..runtime.test_baseline import repo as repo
from ..runtime.test_baseline import stage_case


def retained(*results, applicability="current"):
    gates = [
        dict(
            id=name,
            repository_ids=["api"],
            outcome=result,
            evidence_complete=result is not None,
            exit_code=code,
        )
        for name, result, code in results
    ]
    current = applicability == "current"
    receipt = dict(
        run_id="r",
        members=[dict(id="api")],
        gates=gates,
        behavior_reports=[],
        applicability=applicability,
        limitations=[] if current else [applicability],
        status="complete" if current else "incomplete",
    )
    report = review_run(receipt)
    validate("review/1", report)
    assert report["findings"] == []
    native = {e["id"]: e["native"] for e in report["evidence"]}
    assert [native[o["ref"]] for o in report["observations"]] == list(native.values())
    assert sorted(native.values(), key=lambda g: g["id"]) == sorted(
        gates, key=lambda g: g["id"]
    )
    return report


def test_t5():
    report = retained(("rule", "FAIL", 1), ("runtime", "PASS", 0))
    assert report["status"] == "complete"
    assert sorted(o["result"] for o in report["observations"]) == ["fail", "pass"]


def test_t6():
    report = retained(("baseline", "FAIL", 1), ("candidate", "FAIL", 1))
    assert [o["result"] for o in report["observations"]] == ["fail", "fail"]


def test_t7():
    report = retained(("old-policy", "PASS", 0), applicability="historical")
    assert report["status"] == "incomplete"
    assert report["observations"][0]["applicability"] == "historical"


@pytest.mark.parametrize("reason", ["unsupported oracle", "unstable control"])
def test_t10(repo, reason):
    root, *_ = repo
    empty = review_git(plan_git(inspect_impact(root, staged=True)))
    assert empty["execution"] == "none" and not empty["observations"]
    stage_case(repo, "T2")
    view = inspect_impact(root, staged=True)
    changes = view.selection.changes
    check = dict(
        selection=dict(
            repo=changes.repository.id,
            comparison=asdict(changes.comparison),
            index=view.selection.index,
        ),
        producer="pricing.ts",
        consumer="index.ts",
        expectation=reason,
    )
    report = review_git(plan_git(view, checks=[check]))
    validate("review/1", report)
    assert report["execution"] == "none" and not report["findings"]
    records = {e["id"]: e["native"] for e in report["evidence"]}
    for item in report["observations"]:
        native = records[item["ref"]]
        if item["kind"] == "lead":
            assert native["check"] == check
            assert item["result"] == "unsupported"
        else:
            assert item["range"] == native["range"]
    assert {o["kind"] for o in report["observations"]} == {"change", "lead"}


def test_missing_gate_evidence():
    report = retained(("oracle", None, None), applicability="unknown")
    assert report["observations"][0]["result"] == "unavailable"
    assert report["status"] == "incomplete"
