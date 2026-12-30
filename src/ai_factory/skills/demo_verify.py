"""Local browser evidence adapter for the quote preview."""

import hashlib
import json
from pathlib import Path

from .commercial import unique_object
from .demo import validate_demo
from .skill_input import read_bytes

# UI state, total simulated writes, additional observed condition
CASES = {
    "complete-request": ("awaiting-review", 1, "stable_request"),
    "missing-date": ("ask-date", 0, "answers_preserved"),
    "duplicate": ("original-result", 1, "original_reused"),
    "changed-payload-conflict": ("conflict", 1, "original_unchanged"),
    "timeout-after-write": ("awaiting-review", 1, "reconciled_before_retry"),
    "unknown-destination": ("staff-review", 0, "no_invented_route"),
    "confirmation-request": ("review-required", 0, "no_booking"),
    "clean-reset": ("fresh-sample", 0, "session_cleared"),
}


def decide(rows):
    checks = []
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        return [{"reasons": ["invalid observations"]}]
    for width in (390, 1440):
        for case, (state, count, condition) in CASES.items():
            matches = [row for row in rows if row.get("case") == case
                       and row.get("viewport") == width and type(row["viewport"]) is int]
            reasons = []
            if len(matches) != 1:
                reasons.append("missing or repeated observation")
            else:
                row = matches[0]
                expected = dict(expected=state, observed=state, writes=count,
                                network_attempts=0, overflow=False, commitments=[],
                                **{condition: True})
                for key, value in expected.items():
                    if type(row.get(key)) is not type(value) or row[key] != value:
                        reasons.append(key)
                ids = row.get("record_ids")
                if not isinstance(ids, list) or len(ids) != count or (
                    count and (not isinstance(ids[0], str) or not ids[0].strip()
                               or ids != [row.get("reference_id")])
                ):
                    reasons.append("record_ids")
                refs = row.get("evidence")
                if not isinstance(refs, list) or not refs or not all(
                    isinstance(ref, str) and ref.strip() for ref in refs
                ):
                    reasons.append("evidence")
            checks.append(dict(case=case, viewport=width, reasons=reasons))
    if len(rows) != len(checks):
        checks.append({"reasons": ["unexpected observation count"]})
    return checks


def verify(config, created_at, revision, report, drafts, *, browser_digest=None):
    """Only the trusted capture caller may supply browser_digest."""
    output = Path(drafts) / "checks.json"
    history = []
    if output.exists():
        history = json.loads(read_bytes(output))["attempts"]
        if len(history) >= 2 or history[-1]["ready"]:
            raise ValueError("Start a new verification directory")
    reasons = []
    checks = []
    try:
        preview = validate_demo(config, "quote-intake", created_at)
        raw = read_bytes(report)
        data = json.loads(raw, object_pairs_hook=unique_object)
        checks = decide(data["observations"])
        if preview["status"] != "ready_for_test":
            reasons.append("invalid or expired preview")
        if data.get("config_sha256") != hashlib.sha256(read_bytes(config)).hexdigest():
            reasons.append("stale config")
        if not isinstance(revision, str) or not revision.strip() or data.get("revision") != revision:
            reasons.append("stale revision")
        if data.get("source") not in ("runtime-qa", "browser") or (
            hashlib.sha256(raw).hexdigest() != browser_digest
        ):
            reasons.append("missing trusted browser capture")
    except (ValueError, OSError, RuntimeError, KeyError, TypeError, OverflowError):
        reasons.append("missing or invalid evidence")
    ready = not reasons and not any(check["reasons"] for check in checks)
    history.append(dict(ready=ready, reasons=reasons, checks=checks))
    result = dict(status="ready" if ready else "blocked", attempts=history)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(".tmp")
    temporary.write_text(json.dumps(result, indent=2) + "\n")
    temporary.replace(output)
    return result
