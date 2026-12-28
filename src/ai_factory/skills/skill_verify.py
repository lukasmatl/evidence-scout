"""Read-only criterion assessment using approved packets and public Scout evidence."""

import json
import re
import subprocess
from pathlib import Path

from ..utils.scope import Boundaries, relative
from ..utils.serialization import parse_json
from .skill_input import keyed, read_bytes, require_input, sha256
from .skill_policy import pinned_policy_steps
from .skill_tickets import (
    criterion_entries,
    criterion_text,
    encode,
    nonempty,
    object_row,
    rows,
    strings,
)
from .tool_prerequisites import executable, prerequisite, run_tool


class ScoutRequired(ValueError):
    pass


def require_scout(operation):
    diagnostics = prerequisite("scout", operation)
    if diagnostics:
        item = diagnostics[0]
        raise ScoutRequired(f"{item['code']}: {item['message']}")


def decode(raw):
    return object_row(parse_json(raw.decode("utf-8")))


def scoped_read(root, name, limit=256 * 1024, missing=False):
    require_input(
        isinstance(name, str) and not re.match(r"^[A-Za-z]:", name),
        "Invalid local file path",
    )
    parts = relative(name)
    require_input(parts, "Invalid local file path")
    with Boundaries() as boundaries:
        directory = boundaries.open_workspace(Path(root).resolve())
        for part in parts[:-1]:
            if missing and directory.entry(part) is None:
                return None
            directory = boundaries.directory(directory, part)
        if missing and directory.entry(parts[-1]) is None:
            return None
        return directory.read(parts[-1], limit, single_link=True)[0]


def approved_criteria(packet, story, map_digest):
    mapping = decode(scoped_read(packet, "criterion-map.json"))
    approval = object_row(mapping.pop("approval", None))
    require_input(
        approval.get("decision") == "approve"
        and nonempty(approval.get("actor"))
        and sha256(encode(mapping)) == approval.get("digest") == map_digest,
        "Map approval mismatch",
    )
    raw = scoped_read(packet, "prd.json")
    require_input(sha256(raw) == mapping.get("prd_sha256"), "Native PRD mismatch")
    stories = [
        row for row in rows(decode(raw).get("userStories")) if row.get("id") == story
    ]
    entries = [
        row
        for row in criterion_entries(mapping.get("entries"))
        if row["story_id"] == story
    ]
    keyed(entries, lambda row: row["criterion_id"])
    require_input(
        len(stories) == 1
        and entries
        and stories[0].get("acceptanceCriteria")
        == [criterion_text(row) for row in entries],
        "Criterion coverage mismatch",
    )
    require_input(is_digest(mapping.get("spec_digest")), "Malformed criterion bindings")
    return entries, mapping["spec_digest"]


def is_digest(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) is not None


def local_rule(entry):
    if (entry["evidence_type"], entry["gate"], entry["review_requirement"]) != (
        "inspection",
        None,
        "Verify local file evidence",
    ):
        return None
    rule = object_row(parse_json(entry["success_rule"]))
    kind = rule.get("kind")
    require_input(kind in ("file-exists", "file-sha256"), "Unsupported local file rule")
    fields = {"kind", "path"} if kind == "file-exists" else {"kind", "path", "sha256"}
    require_input(
        set(rule) == fields
        and (kind == "file-exists" or is_digest(rule.get("sha256"))),
        "Malformed local file rule",
    )
    return rule


def capture_local(workspace, entries, story, map_digest, spec_digest):
    rules = [(entry, local_rule(entry)) for entry in entries]
    if any(rule is None for _, rule in rules):
        require_scout("native verification")
    for _, rule in rules:
        if rule is not None:
            require_input(nonempty(rule.get("path")), "Invalid local file path")
    paths = sorted({rule["path"] for _, rule in rules if rule is not None})

    def observe():
        files = []
        for path in paths:
            raw = scoped_read(workspace, path, 16 * 1024 * 1024, missing=True)
            files.append(
                {"path": path, "sha256": sha256(raw) if raw is not None else None}
            )
        return files

    files = observe()
    require_input(files == observe(), "Local workspace inputs changed during capture")
    by_path = {row["path"]: row["sha256"] for row in files}
    observations = []
    for entry, rule in rules:
        if rule is None:
            continue
        actual = by_path[rule["path"]]
        met = actual is not None and (
            rule["kind"] == "file-exists" or actual == rule["sha256"]
        )
        observations.append(
            dict(
                criterion_id=entry["criterion_id"],
                criterion_digest=entry["criterion_digest"],
                rule=rule,
                sha256=actual,
                result="met" if met else "failed",
            )
        )
    return dict(
        schemaVersion=1,
        storyId=story,
        criterionMapDigest=map_digest,
        specDigest=spec_digest,
        workspaceRevision=sha256(encode(files)),
        observations=observations,
    )


def scout_read(workspace, action, identifier):
    require_scout(action)
    require_input(
        isinstance(identifier, str)
        and re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.:-]*", identifier),
        "Invalid Scout identifier (unqualified)",
    )
    try:
        result = run_tool(
            [
                executable("code-scout"),
                "change",
                action,
                identifier,
                "--workspace",
                str(workspace),
                "--format",
                "json",
            ],
            cwd=workspace,
            timeout=15,
            output_limit=1024 * 1024,
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"Scout {action} timed out (failed)") from exc
    except (OSError, ValueError) as exc:
        raise ValueError(f"Scout {action} execution failed (failed)") from exc
    require_input(result.returncode == 0, f"Scout {action} execution failed (failed)")
    try:
        return decode(result.stdout)
    except ValueError as exc:
        raise ValueError(f"Scout {action} invalid output (failed)") from exc


def review_observations(review, digest, entries, receipt, map_digest):
    require_input(
        bool(review) == bool(digest),
        "Review and approved digest must accompany each other",
    )
    if not review:
        return {}
    raw = read_bytes(review)
    require_input(sha256(raw) == digest, "Review decision digest mismatch")
    decision = decode(raw)
    require_input(
        nonempty(decision.get("actor"))
        and decision.get("decision") == "approve"
        and decision.get("criterionMapDigest") == map_digest
        and all(
            decision.get(key) == receipt[key]
            for key in ("run_id", "candidate_digest", "policy_digest")
        ),
        "Review approval or run binding mismatch",
    )
    criteria = {entry["criterion_id"]: entry for entry in entries}
    observations = keyed(
        rows(decision.get("observations")), lambda row: row.get("criterion_id")
    )
    for identifier, row in observations.items():
        entry = criteria.get(identifier)
        require_input(
            entry
            and all(
                row.get(key) == entry[key]
                for key in ("criterion_digest", "evidence_type")
            )
            and all(nonempty(row.get(key)) for key in ("tool_version", "scope", "path"))
            and row.get("result") in ("met", "failed"),
            "Invalid criterion observation",
        )
        require_input(
            sha256(scoped_read(Path(review).parent, row["path"])) == row.get("sha256"),
            "Reviewed artifact mismatch",
        )
    return observations


def scenario_rule(entry):
    explicit_review = entry["review_requirement"] == "Review observed scenario"
    try:
        rule = parse_json(entry["success_rule"])
    except ValueError:
        if explicit_review:
            raise
        return None
    if not explicit_review and (
        not isinstance(rule, dict) or rule.get("kind") != "behavior-scenario"
    ):
        return None
    rule = object_row(rule)
    require_input(
        set(rule) == {"kind", "scenario_id"}
        and rule["kind"] == "behavior-scenario"
        and nonempty(rule["scenario_id"])
        and entry["evidence_type"] == "gate"
        and entry["gate"],
        "Invalid behavior scenario mapping",
    )
    return rule["scenario_id"]


def scenario_evidence(entry, scenario, observation, steps, gates, artifacts, receipt):
    binding = entry["gate"]
    gate_id = binding["id"]
    step = steps.get(gate_id, {})
    gate = gates.get(gate_id, {})
    if not (
        step.get("required") is True
        and step.get("behavior_report") is True
        and binding["scope"] == "workspace"
        and gate.get("scope") == "workspace"
    ):
        return "unobserved", None
    ref = gate.get("behavior_report")
    name = f"gates/{gate_id}.behavior.json"
    if not (
        isinstance(ref, dict)
        and ref.get("name") == name
        and is_digest(ref.get("sha256"))
        and artifacts.get(name) == ref
    ):
        return "unobserved", None
    reports = keyed(
        rows(receipt.get("behavior_reports", [])), lambda row: row.get("gate_id")
    )
    behavior = reports.get(gate_id)
    if not behavior or any(
        behavior.get(key) != receipt[key]
        for key in ("run_id", "candidate_digest", "policy_digest")
    ):
        return "unobserved", None
    raw = json.dumps(behavior, sort_keys=True, default=str).encode()
    if sha256(raw) != ref["sha256"] or len(raw) != ref.get("size_bytes"):
        return "unobserved", None
    scenarios = keyed(
        rows(behavior.get("observations")), lambda row: row.get("scenario_id")
    )
    checks = keyed(
        rows(behavior.get("checks")),
        lambda row: (row.get("scenario_id"), row.get("assertion_id")),
    )
    scenario_row = scenarios.get(scenario)
    matching = [row for (sid, _), row in checks.items() if sid == scenario]
    if not scenario_row or not matching:
        return "unobserved", None
    evidence = {
        "scenarioId": scenario,
        "artifact": ref,
        "passed": scenario_row.get("passed") is True,
    }
    if (
        behavior.get("passed") is not True
        or scenario_row.get("passed") is not True
        or any(row.get("passed") is not True for row in matching)
    ):
        return "failed", evidence
    if not observation or (
        observation.get("scenario_id") != scenario
        or observation.get("behavior_artifact_sha256") != ref["sha256"]
    ):
        return "unobserved", evidence
    return ("supported" if observation["result"] == "met" else "failed"), evidence


def native_assess(
    workspace, story, entries, map_digest, capture, review, review_digest, report
):
    from scout_core.storage import components

    name = "/".join(components("code-scout", "colibri-session.json"))
    state = decode(scoped_read(workspace, name))
    change, session, request = (
        object_row(state.get(key)) for key in ("change", "session", "request")
    )
    require_input(
        "pending" in state
        and (state["pending"] is None or state["pending"] is False)
        and change.get("label") == story,
        "Admission mismatch (unqualified)",
    )
    run = decode(read_bytes(capture))
    receipt = scout_read(workspace, "evidence", run.get("run_id"))
    fields = (
        "session_id",
        "attempt_id",
        "run_id",
        "scope",
        "candidate_digest",
        "policy_digest",
        "checkpoint_id",
        "outcome",
    )
    report["verification"] = {
        key: receipt.get(key)
        for key in (*fields, "current_applicability", "result", "gates")
    }
    require_input(
        receipt.get("schema_version") == 1
        and all(
            nonempty(run.get(key)) and receipt.get(key) == run[key] for key in fields
        ),
        "Capture identity mismatch",
    )
    require_input(
        receipt["scope"] == "task"
        and receipt["session_id"]
        == session.get("session_id")
        == change.get("session_id")
        and receipt["attempt_id"] == change.get("change_id")
        and nonempty(change.get("before_checkpoint_id"))
        and object_row(object_row(receipt.get("impact")).get("task_window")).get(
            "before_checkpoint_id"
        )
        == change["before_checkpoint_id"]
        and receipt["policy_digest"] == session.get("policy_digest"),
        "Task or policy identity mismatch (unqualified)",
    )
    current = scout_read(workspace, "show", change["change_id"])
    attempt = object_row(current.get("attempt"))
    require_input(
        attempt.get("id") == change["change_id"]
        and attempt.get("label") == story
        and attempt.get("before_checkpoint_id") == change["before_checkpoint_id"]
        and attempt.get("session_id") == session["session_id"]
        and any(
            row.get("run_id") == receipt["run_id"] for row in rows(current.get("runs"))
        ),
        "Native change mapping mismatch (unqualified)",
    )
    live_run = next(
        row for row in rows(current["runs"]) if row.get("run_id") == receipt["run_id"]
    )
    if (
        live_run.get("outcome") != receipt["outcome"]
        or object_row(live_run.get("current_applicability")).get("status") != "matches"
    ):
        report["gaps"].append("Candidate no longer matches live change evidence")
    if attempt.get("lifecycle") != "active":
        report["gaps"].append("Change is no longer active (unqualified)")
    policy, profile = request.get("policy"), request.get("profile")
    require_input(
        nonempty(policy) and nonempty(profile), "Missing admitted policy or profile"
    )
    steps = pinned_policy_steps(
        read_bytes(workspace / policy), receipt["policy_digest"], profile
    )
    gates = keyed(rows(receipt.get("gates")), lambda gate: gate.get("id"))
    require_input(
        set(gates) == {step["id"] for step in steps} and len(gates) == len(steps),
        "Gate inventory mismatch",
    )
    artifacts = keyed(rows(receipt.get("artifacts")), lambda row: row.get("name"))
    passed = {}
    required_count = 0
    for step in steps:
        gate = gates[step["id"]]
        require_input(
            gate.get("scope") == step["scope"]
            and sorted(strings(gate.get("repository_ids")))
            == sorted(step["repositories"])
            and gate.get("argv") == step["argv"]
            and gate.get("required") is step["required"]
            and gate.get("candidate_digest") == receipt["candidate_digest"],
            "Gate binding mismatch",
        )
        passed[step["id"]] = (
            gate.get("outcome") == "PASS"
            and type(gate.get("exit_code")) is int
            and gate["exit_code"] == 0
            and gate.get("evidence_complete") is True
        )
        if passed[step["id"]]:
            for stream in ("stdout", "stderr"):
                ref = object_row(gate.get(stream))
                name = f"gates/{step['id']}.{stream}.log"
                require_input(
                    ref.get("name") == name
                    and is_digest(ref.get("sha256"))
                    and type(ref.get("size_bytes")) is int
                    and ref["size_bytes"] >= 0
                    and type(ref.get("original_size_bytes")) is int
                    and ref["original_size_bytes"] >= 0
                    and isinstance(ref.get("truncated"), bool)
                    and artifacts.get(name) == ref,
                    "Gate evidence reference mismatch",
                )
        if step["required"]:
            required_count += 1
            if not passed[step["id"]]:
                report["gaps"].append(
                    f"Required gate {step['id']} {gate.get('outcome')}"
                )
    result = object_row(receipt.get("result"))
    if (
        receipt["outcome"] != "VERIFIED"
        or result.get("outcome") != "VERIFIED"
        or any(
            type(result.get(key)) is not int or result[key] != required_count
            for key in ("required_gate_count", "required_gate_pass_count")
        )
    ):
        report["gaps"].append("Profile lacks a verified result")
    if object_row(receipt.get("current_applicability")).get("status") != "matches":
        report["gaps"].append("Candidate no longer matches")
    observations = review_observations(
        review, review_digest, entries, receipt, map_digest
    )
    by_step = {step["id"]: step for step in steps}
    for entry in entries:
        observation = observations.get(entry["criterion_id"])
        status = (
            "unobserved"
            if observation is None
            else "supported"
            if observation["result"] == "met"
            else "failed"
        )
        binding = entry["gate"]
        if binding:
            gate = gates.get(binding["id"])
            scope = (
                gate["repository_ids"][0]
                if gate and gate["scope"] == "repository"
                else "workspace"
            )
            if not gate or scope != binding["scope"]:
                status = "unobserved"
            elif not passed[binding["id"]]:
                status = "failed"
            elif (
                observation is None
                and entry["evidence_type"] == "gate"
                and entry["review_requirement"] == "Inspect native gate outcome"
            ):
                status = "supported"
        scenario = scenario_rule(entry)
        evidence = None
        if scenario is not None:
            status, evidence = scenario_evidence(
                entry, scenario, observation, by_step, gates, artifacts, receipt
            )
            if not passed.get(binding["id"]):
                status = "failed"
            elif (
                object_row(receipt.get("current_applicability")).get("status")
                != "matches"
                or object_row(live_run.get("current_applicability")).get("status")
                != "matches"
                or attempt.get("lifecycle") != "active"
            ):
                status = "unobserved"
        report["criteria"].append(
            dict(
                id=entry["criterion_id"],
                status=status,
                gate=binding or {},
                observation=observation,
                reviewDigest=review_digest if observation else None,
                runId=receipt["run_id"],
                **(
                    {
                        "scenarioId": scenario,
                        "scenarioEvidence": evidence,
                        "humanReviewRequired": True,
                    }
                    if scenario is not None
                    else {}
                ),
            )
        )
        if status != "supported":
            report["gaps"].append(
                f"{entry['criterion_id']} requires {entry['evidence_type']} "
                "evidence and review: "
                f"{entry['review_requirement']}"
            )


def assess_verification(
    workspace,
    story,
    packet,
    map_digest,
    provider="code-scout",
    capture=None,
    review=None,
    review_digest=None,
):
    report = dict(
        schemaVersion=1, storyId=story, acceptance="blocked", criteria=[], gaps=[]
    )
    if provider == "code-scout":
        require_scout("admission")
    entries = []
    try:
        workspace = Path(workspace).resolve()
        entries, spec_digest = approved_criteria(packet, story, map_digest)
        report.update(approvedSpecDigest=spec_digest, criterionMapDigest=map_digest)
        if provider == "local":
            evidence = capture_local(workspace, entries, story, map_digest, spec_digest)
            require_input(
                evidence
                == capture_local(workspace, entries, story, map_digest, spec_digest),
                "Local workspace revision mismatch",
            )
            observations = {
                row["criterion_id"]: row for row in evidence["observations"]
            }
            for entry in entries:
                observation = observations.get(entry["criterion_id"])
                status = (
                    "unobserved"
                    if observation is None
                    else "supported"
                    if observation["result"] == "met"
                    else "failed"
                )
                report["criteria"].append(
                    dict(
                        id=entry["criterion_id"],
                        status=status,
                        gate=entry["gate"] or {},
                        observation={
                            **observation,
                            "workspaceRevision": evidence["workspaceRevision"],
                        }
                        if observation
                        else None,
                        reviewDigest=None,
                        runId=None,
                    )
                )
                if status != "supported":
                    report["gaps"].append(
                        f"{entry['criterion_id']}: local evidence {status}"
                    )
        else:
            native_assess(
                workspace,
                story,
                entries,
                map_digest,
                capture,
                review,
                review_digest,
                report,
            )
        if not report["gaps"]:
            report["acceptance"] = "accepted"
    except ScoutRequired:
        raise
    except (ValueError, OSError, TypeError, KeyError) as exc:
        report["gaps"].append(str(exc))
        covered = {row["id"] for row in report["criteria"]}
        for entry in entries:
            if entry["criterion_id"] not in covered:
                report["criteria"].append(
                    dict(
                        id=entry["criterion_id"],
                        status="unobserved",
                        gate=entry["gate"] or {},
                    )
                )
    return report
