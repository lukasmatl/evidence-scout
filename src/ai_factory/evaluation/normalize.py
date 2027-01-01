"""Decode private Tier 1 evidence before policy projection."""

import hashlib
import json
import re
from dataclasses import dataclass, replace

from .models import CheckOutcome, Finding, Identity
from .skillevaluator import FLAGS, VERSION, Inventory, RunResult

BASELINE = {
    "schema": "Schema & Repository Governance",
    "version": "Semantic Version Validation",
    "security": "Security Scan",
    "pii": "PII Scan",
    "license": "License Compliance",
    "code-integrity": "Code Integrity & Hygiene",
    "unicode": "Unicode Smuggling Detection",
    "quality": "QUALITY",
    "lint": "SCRIPT_LINT",
}
SCANNERS = {"security": "skillspector", "secrets": "gitleaks"}


@dataclass(frozen=True)
class Coverage:
    verdict: str | None
    checks: tuple[CheckOutcome, ...]
    scanners: tuple[tuple[str, str], ...]
    failure_kind: str | None
    blocking: bool


def decode(tool: Inventory, run: RunResult, *, audit=False) -> Coverage:
    scanners = tuple((name, version) for name, _, version in tool.scanners)
    required = dict(BASELINE)
    if audit:
        required["audit"] = "Dependency Audit"
    report = run.report.data if run.report else {}
    failure = None if run.outcome == "completed" else run.outcome
    if (
        tool.version != VERSION
        or tool.settings != FLAGS
        or report.get("version") != VERSION
    ):
        failure = failure or "unsupported_report"
        report = {}

    if not dict(scanners).get("gitleaks"):
        failure = failure or "missing_scanner"
    verdict = report.get("overall_status")
    if run.returncode != 0 and not run.finding_exit:
        failure = failure or "process_error"
    if verdict not in ("passed", "failed") or report.get("overall_passed") is not (
        verdict == "passed"
    ):
        failure = failure or "invalid_verdict"

    blocking = verdict == "failed"
    statuses = {}
    for row in report.get("results", []):
        status = row["status"]
        if status == "failed":
            blocking = True
        elif status != "passed":
            failure = failure or "check_error"

        for finding in row["findings"]:
            if str(finding.get("severity")).lower() in ("high", "critical"):
                blocking = True
        statuses.setdefault(row["validator"], set()).add(status)

    checks = []
    for name, validator in required.items():
        values = statuses.get(validator, set())
        errors = values - {"passed", "failed"}
        if errors:
            status = min(errors)
        elif "failed" in values:
            status = "failed"
        elif values:
            status = "passed"
        else:
            status = "absent"
        if name in SCANNERS and not dict(scanners).get(SCANNERS[name]):
            status = "unavailable"
            failure = failure or "missing_scanner"
        checks.append(CheckOutcome(name, status in ("passed", "failed"), status))
    if report.get("incomplete_scans") or any(not check.completed for check in checks):
        failure = failure or "incomplete_coverage"
    return Coverage(verdict, tuple(checks), scanners, failure, blocking)


LEVELS = ("unclassified", "info", "low", "medium", "high", "critical")


def normalize_findings(identity: Identity, rows: list[dict]) -> tuple[Finding, ...]:
    names = {value: key for key, value in BASELINE.items()}
    names["Dependency Audit"] = "audit"
    grouped = {}
    for row in rows:
        for item in row["findings"]:
            rule = item.get("rule_id") or item.get("check_name") or row["validator"]
            if not isinstance(rule, str) or not re.fullmatch(r"[\w.-]{1,100}", rule):
                rule = "unknown"
            path = item.get("path") or item.get("file_path")
            if not isinstance(path, str) or not all(
                part not in (".", "..") and re.fullmatch(r"[\w. -]+", part)
                for part in path.split("/")
            ):
                path = None
            raw = item.get("severity")
            level = str(raw).lower()
            if level not in LEVELS:
                level = "unclassified"
                raw = None
            line = item.get("line", item.get("line_number"))
            if type(line) is not int or line <= 0:
                line = None

            vendor = item.get("fingerprint")
            if isinstance(vendor, str) and vendor.strip():
                key = ["vendor", vendor]
            else:
                message = str(item.get("message") or "")
                message = re.sub(
                    r"(?i)\b(?:run(?:[ _-]?id)?|line)\s*[:=#]?\s*[\w-]+",
                    "",
                    message,
                )
                key = [
                    identity.scope,
                    identity.origin,
                    identity.logical_id,
                    rule,
                    path,
                    " ".join(message.split()),
                ]
            digest = hashlib.sha256(json.dumps(key).encode()).hexdigest()
            finding = Finding(
                rule, raw, level, f"Reported by {rule}", digest, path, line
            )
            key = (names.get(row["validator"]), digest)
            finding = replace(finding, check=key[0])
            previous = grouped.get(key)
            if previous:
                if LEVELS.index(previous.severity) >= LEVELS.index(level):
                    finding = previous
                finding = replace(finding, count=previous.count + 1)
            grouped[key] = finding
    return tuple(grouped.values())
