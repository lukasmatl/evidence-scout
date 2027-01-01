"""Installation policy for normalized evaluation evidence."""

from collections.abc import Iterable

from ..evaluation.models import (
    Decision,
    Execution,
    Finding,
    Identity,
    Probe,
    TargetResult,
)
from ..evaluation.normalize import Coverage

POLICY_VERSION = 1
PRIORITY: tuple[Decision, ...] = ("block", "incomplete", "warn", "pass")


def decide_target(
    identity: Identity,
    evaluator: Probe,
    execution: Execution,
    coverage: Coverage,
    findings: tuple[Finding, ...] = (),
) -> TargetResult:
    levels = {finding.severity for finding in findings}
    blockers = []
    gaps = []
    if coverage.blocking or coverage.verdict == "failed":
        blockers.append("upstream_block")
    if levels & {"high", "critical"}:
        blockers.append("high_or_critical")
    if execution.state != "complete" or execution.failure_kind:
        gaps.append(execution.failure_kind or execution.state)
    if evaluator.failure:
        gaps.append(evaluator.failure)
    if coverage.failure_kind:
        gaps.append(coverage.failure_kind)
    if coverage.verdict not in ("passed", "failed"):
        gaps.append("unknown_verdict")
    if not coverage.checks or any(not check.completed for check in coverage.checks):
        gaps.append("incomplete_coverage")
    if levels - {"info", "low", "medium", "high", "critical"}:
        gaps.append("unclassified_risk")

    decision: Decision
    if blockers:
        decision = "block"
    elif gaps:
        decision = "incomplete"
    elif findings:
        decision = "warn"
    else:
        decision = "pass"
    reasons = blockers + gaps or (["nonblocking_findings"] if findings else [])
    return TargetResult(
        identity,
        evaluator,
        execution,
        decision,
        coverage.checks,
        findings,
        reasons=tuple(dict.fromkeys(reasons)),
        policy_failure=gaps[0] if gaps else None,
    )


def aggregate(targets: Iterable[TargetResult]) -> Decision:
    decisions = {target.decision for target in targets}
    if not decisions:
        raise ValueError("Expected at least one evaluation target")
    return min(decisions, key=PRIORITY.index)
