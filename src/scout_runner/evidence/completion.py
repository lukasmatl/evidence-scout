"""Assess the active task under the controller lock."""

import json
import subprocess
from hashlib import sha256
from pathlib import Path

from code_scout.verification import finish_attempt, finish_session, inspect_run, verify
from code_scout.verification.contracts import (
    Applicability,
    GateOutcome,
    RunScope,
    VerificationOutcome,
)
from scout_runner.coverage import selected_profile
from scout_runner.policy import read_policy
from scout_runner.storage.journal import Journal, verification_directory


def review(root: Path, run: str, runner_id: str | None = None) -> dict:
    try:
        process = subprocess.run(
            [
                "review-scout",
                "review",
                "--run-id",
                run,
                *(["--runner-id", runner_id] if runner_id else []),
                "--workspace",
                str(root),
                "--format",
                "json",
            ],
            capture_output=True,
            timeout=60,
            check=False,
        )
        report = json.loads(process.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return dict(complete=False, findings=[])
    valid = (
        isinstance(report, dict)
        and report.get("schema") == "review/1"
        and isinstance(report.get("scope"), dict)
        and report["scope"].get("run_id") == run
        and isinstance(report.get("findings"), list)
    )
    return dict(
        complete=valid
        and process.returncode == 0
        and report.get("status") == "complete"
        and report.get("coverage", {}).get("required") == "complete",
        findings=report["findings"] if valid else [],
        exit_code=process.returncode,
    )


def complete(
    journal: Journal,
    config: Path,
    story_id: str | None = None,
    *,
    retained: dict | None = None,
) -> dict | bool:
    snapshot = journal.snapshot()
    store = verification_directory(snapshot)
    root = Path(snapshot["runs"][0]["workspace"])
    stories = snapshot["stories"]
    if story_id is None:
        if not stories or any(
            item["state"] != "accepted"
            or not item["receipt"]
            or item["session_id"] != stories[0]["session_id"]
            for item in stories
        ):
            raise ValueError("unfinished session")
        row = stories[0]
    else:
        row = next(item for item in snapshot["stories"] if item["story_id"] == story_id)
    hashes = json.loads(row["input_hashes"])
    if (story_id is not None and row["state"] != "active") or sha256(
        (root / config).read_bytes()
    ).hexdigest() != hashes["config"]:
        raise ValueError("inactive story or changed config")
    policy = read_policy(root, config)
    if sha256(policy.policy.read_bytes()).hexdigest() != hashes["policy"]:
        raise ValueError("policy changed")
    profile = selected_profile(policy)
    session = row["session_id"]
    attempt = row["attempt_id"] if story_id is not None else None
    scope = RunScope.TASK if story_id is not None else RunScope.SESSION
    if retained is None:
        with journal.transition(
            f"verify.{attempt}.{len(snapshot['events'])}", "verify.intent"
        ) as cursor:
            if cursor.execute("SELECT cancel_requested FROM runs").fetchone()[0]:
                raise ValueError("cancelled")
        if story_id is None:
            candidate = verify(
                workspace_root=root, verification_dir=store, session_id=session
            )
        else:
            candidate = verify(
                workspace_root=root,
                verification_dir=store,
                session_id=session,
                attempt_id=attempt,
            )
        run = candidate["run_id"]
        evidence = inspect_run(workspace_root=root, verification_dir=store, run_id=run)
        with journal.transition(
            f"verified.{run}", "verify.result", json.dumps(evidence).encode()
        ) as cursor:
            if story_id is not None:
                cursor.execute(
                    "INSERT INTO evidence SELECT run_id,story_id,launch_id,?,?,?,? "
                    "FROM turns WHERE story_id=? ORDER BY rowid DESC LIMIT 1",
                    (
                        run,
                        candidate["candidate_digest"],
                        json.dumps(
                            [
                                g["id"]
                                for g in evidence["gates"]
                                if g["outcome"] == GateOutcome.FAIL
                            ]
                        ),
                        "observed",
                        story_id,
                    ),
                )
    else:
        candidate = retained
        run = candidate["run_id"]
        evidence = inspect_run(workspace_root=root, verification_dir=store, run_id=run)
    if (
        evidence["session_id"] != session
        or evidence["attempt_id"] != attempt
        or evidence["policy_digest"] != hashes["policy"]
        or RunScope(evidence["scope"]) is not scope
        or any(
            evidence[key] != candidate[key]
            for key in ("run_id", "checkpoint_id", "candidate_digest")
        )
        or Applicability(evidence["current_applicability"]["status"])
        is not Applicability.MATCHES
    ):
        raise ValueError("candidate mismatch")
    outcome = VerificationOutcome(evidence["outcome"])
    gates = {gate["id"]: gate for gate in evidence["gates"]}
    required = {gate.id for gate in profile.gates if gate.required}
    for item in stories if story_id is None else [row]:
        for criterion in json.loads(item["input_hashes"])["criteria"]:
            required.update(criterion["gates"])
    if story_id is None and outcome is VerificationOutcome.FAILED:
        return False
    if story_id and outcome is VerificationOutcome.FAILED:
        failed = []
        for name in sorted(required):
            gate = gates[name]
            status = GateOutcome(gate["outcome"])
            if (
                not gate["evidence_complete"]
                or gate["candidate_digest"] != evidence["candidate_digest"]
                or status not in (GateOutcome.PASS, GateOutcome.FAIL)
            ):
                raise ValueError("incomplete failure")
            if status is GateOutcome.FAIL:
                failed.append(name)
        if not failed:
            raise ValueError("missing failed gate")
        delta = []
        editable = dict(policy.stories)[story_id].editable
        for member in evidence["impact"]["task_window"]["members"]:
            for change in member["changed_files"]:
                for side in ("old_path", "new_path"):
                    if change[side]:
                        path = (
                            Path(member["repository_root"]) / change[side]
                        ).resolve()
                        if not any(path.is_relative_to(base) for base in editable):
                            raise ValueError("outside story scope")
                        delta.append((side, str(path.relative_to(root))))
        return dict(
            scoped_delta=delta,
            task_window=evidence["impact"]["task_window"],
            run_id=run,
            candidate=evidence["candidate_digest"],
            failed_ids=failed,
            diagnostics=[
                dict(id=name, exit_code=gates[name].get("exit_code")) for name in failed
            ],
        )
    if outcome is not VerificationOutcome.VERIFIED or any(
        GateOutcome(gates[name]["outcome"]) is not GateOutcome.PASS
        or not gates[name]["evidence_complete"]
        or gates[name]["candidate_digest"] != evidence["candidate_digest"]
        for name in required
    ):
        raise ValueError("incomplete verification")
    record_review(root, run, journal, snapshot, store, policy.review)
    if retained is None:
        with journal.transition(f"finish.{run}", "finish.intent") as cursor:
            if cursor.execute("SELECT cancel_requested FROM runs").fetchone()[0]:
                raise ValueError("cancelled")
    if story_id is None:
        result = finish_session(
            workspace_root=root, verification_dir=store, session_id=session, run_id=run
        )
    else:
        result = finish_attempt(
            workspace_root=root, verification_dir=store, attempt_id=attempt, run_id=run
        )
    if (
        Applicability(result["current_applicability"]["status"])
        is not Applicability.MATCHES
    ):
        raise ValueError("stale receipt")
    if story_id is None:
        if (
            result["receipt"]["run_id"] != run
            or result["receipt"]["attempt_id"] is not None
        ):
            raise ValueError("wrong aggregate receipt")
        with journal.transition(
            f"delivered.{run}", "delivered", json.dumps(result).encode()
        ) as cursor:
            cursor.execute(
                "UPDATE runs SET status='delivered',final_receipt=? "
                "WHERE cancel_requested=0",
                (json.dumps(result["receipt"]),),
            )
            if not cursor.rowcount:
                raise ValueError("cancelled")
        return True
    receipt = json.dumps(result["receipt"])
    with journal.transition(f"accepted.{run}", "accepted", receipt.encode()) as cursor:
        cursor.execute(
            "UPDATE stories SET state='accepted',receipt=? WHERE story_id=?",
            (receipt, story_id),
        )
    return True


def failed_checks(root, receipt, store):
    report = inspect_run(
        workspace_root=root, verification_dir=store, run_id=receipt["scout_run_id"]
    )
    if report["candidate_digest"] != receipt["candidate_digest"]:
        raise ValueError("candidate mismatch")
    gates = [
        g
        for g in report["gates"]
        if g["outcome"] == "FAIL" and g["id"] in json.loads(receipt["gate_ids"])
    ]
    if not gates:
        raise ValueError("no failed check")
    return report, gates


def retry_checks(root, run_id, story, expected):
    from scout_runner.storage.journal import open_journal

    with open_journal(root, run_id) as journal:
        snapshot = journal.snapshot()
        store = verification_directory(snapshot)
        row = next(s for s in snapshot["stories"] if s["story_id"] == story)
        prior = next(
            e for e in reversed(snapshot["evidence"]) if e["story_id"] == story
        )
        status = snapshot["runs"][0]
        if (
            prior["scout_run_id"] != expected
            or row["state"] != "active"
            or status["cancel_requested"]
            or status["final_receipt"]
        ):
            raise ValueError("inactive or superseded")
        report, gates = failed_checks(root, prior, store)
        inputs = next(
            json.loads(e["payload"])
            for e in snapshot["events"]
            if e["type"] == "inputs"
        )
        hashes = json.loads(row["input_hashes"])
        config = Path(inputs["config"])
        policy = read_policy(root, config)
        configured = {g.id for g in selected_profile(policy).gates}
        if (
            report["current_applicability"]["status"] != "matches"
            or report["attempt_id"] != row["attempt_id"]
            or report["session_id"] != row["session_id"]
            or report["policy_digest"] != hashes["policy"]
            or sha256(policy.policy.read_bytes()).hexdigest() != hashes["policy"]
            or sha256(config.read_bytes()).hexdigest() != hashes["config"]
            or any(g["id"] not in configured for g in gates)
        ):
            raise ValueError("stale or ineligible")
        with journal.transition(f"retry.{expected}", "retry.intent"):
            pass
        result = verify(
            workspace_root=root,
            verification_dir=store,
            session_id=row["session_id"],
            attempt_id=row["attempt_id"],
            expected_digest=prior["candidate_digest"],
        )
        receipt = result["run_id"]
        observed = inspect_run(
            workspace_root=root, verification_dir=store, run_id=receipt
        )
        failures = [g["id"] for g in observed["gates"] if g["outcome"] != "PASS"]
        with journal.transition(f"retry.result.{receipt}", "retry.result") as db:
            db.execute(
                "INSERT INTO evidence VALUES(?,?,?,?,?,?,?)",
                (
                    journal.run_id,
                    story,
                    prior["launch_id"],
                    receipt,
                    result["candidate_digest"],
                    json.dumps(failures),
                    "observed",
                ),
            )
        return receipt


def record_review(root, run, journal, snapshot, store, mode):
    if mode != "disabled":
        runner_id = snapshot["runs"][0]["id"] if store is not None else None
        assessment = review(root, run, runner_id)
        with journal.transition(
            f"review.{run}.{len(snapshot['events'])}",
            "review.result",
            json.dumps(dict(run_id=run, mode=mode, **assessment)).encode(),
        ):
            pass
        if mode == "required" and not assessment["complete"]:
            raise ValueError("incomplete required review")
