"""Read verified run identities without exposing commands or logs."""

import hashlib
import json
from pathlib import Path
from uuid import UUID

from code_scout.core.errors import CodeScoutError
from code_scout.verification.service import inspect_run
from code_scout.verification.roots import verification_path
from scout_core.storage import run_directory


def inspect_receipt(workspace: Path, run_id: str, runner_id: UUID | None = None) -> dict:
    try:
        store = (
            run_directory(workspace, str(runner_id)) / "verification"
            if runner_id is not None else None
        )
        run = inspect_run(
            workspace_root=workspace, verification_dir=store, run_id=run_id, include_behavior_reports=True
        )
        data = (
            verification_path(workspace, store, "runs", run_id)
            / "candidate.json"
        ).read_bytes()
        if run["run_id"] != run_id or not any(
            item["name"] == "candidate.json"
            and item["sha256"] == hashlib.sha256(data).hexdigest()
            for item in run["artifacts"]
        ):
            raise ValueError
        return adapt(run, json.loads(data))
    except (CodeScoutError, OSError, ValueError, KeyError, TypeError, AttributeError):
        return {
            "run_id": run_id,
            "status": "incomplete",
            "applicability": "unknown",
            "members": [],
            "gates": [],
            "behavior_reports": [],
            "limitations": ["Unverifiable retained evidence"],
        }


def adapt(run, candidate):
    if (
        candidate["id"] != run["checkpoint_id"]
        or candidate["workspace_digest"] != run["candidate_digest"]
    ):
        raise ValueError
    current = (run.get("current_applicability") or {}).get("status")
    applicability = {"matches": "current", "different": "historical"}.get(
        current, "unknown"
    )
    expected = dict(candidate.get("member_digests", []))
    members = []
    missing = []
    for member in candidate.get("members", []):
        key = member["id"]
        if (
            not member.get("content_digest")
            or expected.pop(key, None) != member["content_digest"]
        ):
            raise ValueError
        members.append(
            {field: member.get(field) for field in ("id", "role", "content_digest")}
        )
    if expected or not members:
        missing.append("Missing retained members")
    gates = []
    reports = []
    by_gate = {report["gate_id"]: report for report in run.get("behavior_reports", [])}
    for gate in run.get("gates", []):
        if gate["candidate_digest"] != run["candidate_digest"]:
            raise ValueError
        if gate.get("required", True) and (
            not gate.get("evidence_complete")
            or gate.get("outcome") not in ("PASS", "FAIL", "TIMEOUT", "ERROR")
        ):
            missing.append(f"Incomplete gate {gate['id']}")
        gates.append(
            {
                field: gate.get(field)
                for field in (
                    "id",
                    "scope",
                    "repository_ids",
                    "candidate_digest",
                    "required",
                    "outcome",
                    "exit_code",
                    "evidence_complete",
                    "behavior_report",
                )
            }
        )
        if gate.get("behavior_report"):
            report = by_gate.get(gate["id"])
            if report is None:
                missing.append("Missing behavior report")
                continue
            reports.append(
                {
                    field: report.get(field)
                    for field in (
                        "run_id",
                        "gate_id",
                        "candidate_digest",
                        "policy_digest",
                        "passed",
                    )
                }
                | {
                    "observations": [
                        {
                            key: item[key]["sha256"]
                            for key in ("expected", "actual", "fixture")
                        }
                        for item in report["observations"]
                    ]
                }
            )
    identity = {
        key: run.get(key)
        for key in (
            "run_id",
            "session_id",
            "attempt_id",
            "checkpoint_id",
            "candidate_digest",
            "policy_digest",
            "outcome",
        )
    }
    if (
        not all(identity.values())
        or "gates" not in run
        or "checkpoint_blobs" not in run
    ):
        missing.append("Missing receipt fields")
    if applicability != "current":
        missing.append(applicability)
    return {
        **identity,
        "members": members,
        "missing_members": sorted(expected),
        "checkpoint_blobs": run.get("checkpoint_blobs", []),
        "gates": gates,
        "behavior_reports": reports,
        "applicability": applicability,
        "limitations": missing,
        "status": "incomplete" if missing else "complete",
    }
