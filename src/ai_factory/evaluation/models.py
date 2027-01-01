"""Private evaluation records and explicit public projections."""

from dataclasses import dataclass
from typing import Literal

Scope = Literal["bundled", "project", "external"]
Decision = Literal["pass", "warn", "block", "incomplete"]


@dataclass(frozen=True)
class Identity:
    origin: str
    logical_id: str
    scope: Scope


@dataclass(frozen=True)
class Snapshot:
    identity: Identity
    content_digest: str | None
    file_count: int | None


@dataclass(frozen=True)
class Probe:
    name: str
    version: str | None = None
    scanner_version: str | None = None
    failure: str | None = None


@dataclass(frozen=True)
class Execution:
    state: Literal["complete", "failed", "skipped"]
    failure_kind: str | None = None
    exit_code: int | None = None
    duration_ms: int | None = None
    report_digest: str | None = None


@dataclass(frozen=True)
class CheckOutcome:
    name: str
    completed: bool
    verdict: str | None = None


@dataclass(frozen=True)
class Finding:
    rule_id: str | None
    original_severity: str | None
    severity: str | None
    sanitized_message: str | None
    fingerprint: str
    relative_path: str | None = None
    line: int | None = None
    count: int = 1

    check: str | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "check": self.check,
            "ruleId": self.rule_id,
            "originalSeverity": self.original_severity,
            "severity": self.severity,
            "message": self.sanitized_message,
            "fingerprint": self.fingerprint,
            "path": self.relative_path,
            "line": self.line,
            "count": self.count,
        }


@dataclass(frozen=True)
class TargetResult:
    identity: Identity
    evaluator: Probe
    execution: Execution
    decision: Decision
    required_checks: tuple[CheckOutcome, ...] | None = None
    findings: tuple[Finding, ...] = ()
    tier: int = 1
    reasons: tuple[str, ...] = ()
    policy_failure: str | None = None

    def to_dict(self) -> dict[str, object]:
        checks = self.required_checks
        return {
            "schemaVersion": 1,
            "skillId": self.identity.logical_id,
            "origin": self.identity.origin,
            "scope": self.identity.scope,
            "tier": self.tier,
            "evaluator": {
                "name": self.evaluator.name,
                "version": self.evaluator.version,
            },
            "execution": self.execution.state,
            "failureKind": self.execution.failure_kind or self.policy_failure,
            "reasons": list(self.reasons),
            "coverage": {
                "required": len(checks) if checks is not None else None,
                "completed": sum(check.completed for check in checks)
                if checks is not None
                else None,
            },
            "findings": [finding.to_dict() for finding in self.findings],
            "decision": self.decision,
            "installationAllowed": self.decision in ("pass", "warn"),
        }


@dataclass(frozen=True)
class RunSummary:
    run_id: str
    targets: tuple[TargetResult, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "schemaVersion": 1,
            "runId": self.run_id,
            "targets": [target.to_dict() for target in self.targets],
        }
