"""Render selected facts without attributing failures to a change."""

from review_scout.planning.bundles import plan_run


def review_run(receipt, digest=None):
    plan = plan_run(receipt, digest)
    scope = plan["scope"] | {
        key: receipt[key]
        for key in (
            "run_id",
            "checkpoint_id",
            "candidate_digest",
            "policy_digest",
            "members",
            "missing_members",
            "applicability",
        )
        if key in receipt
    }
    reports = {r["gate_id"]: r for r in receipt["behavior_reports"]}
    evidence, observations = [], []
    for ref, record in plan["evidence"].items():
        gate = record["gate"]
        native = dict(gate)
        if gate["id"] in reports:
            native["report"] = reports[gate["id"]]
        evidence.append(dict(id=ref, native=native))
        result = gate["outcome"]
        available = gate["evidence_complete"] and result in (
            "PASS",
            "FAIL",
            "TIMEOUT",
            "ERROR",
        )
        observations.append(
            dict(
                ref=ref,
                kind="gate",
                applicability=receipt["applicability"],
                result=result.lower() if available else "unavailable",
            )
        )
    return _review(
        scope,
        receipt["status"],
        "unknown",
        receipt["limitations"],
        evidence,
        observations,
        "retained" if evidence else "none",
    )


def review_git(plan, dependencies="unknown"):
    evidence, observations = [], []
    for ref, change in plan["changes"].items():
        if change["excluded"]:
            continue
        evidence.append(dict(id=ref, native=change))
        observations.append(
            dict(
                ref=ref,
                kind="change",
                result="changed",
                path=change.get(change["side"]) or change["new"] or change["old"],
                side=change["side"],
                range=change["range"],
                repo=change["repo"],
            )
        )
    for ref, record in plan["evidence"].items():
        evidence.append(dict(id=ref, native=record))
        if "check" in record:
            check = record["check"]
            observations.append(
                dict(
                    ref=ref,
                    kind="lead",
                    result="unsupported",
                    consumer=check["consumer"],
                )
            )
    gaps = plan["unresolved_edges"] + [
        f"Unsupported path {path}" for path in plan["excluded_paths"]
    ]
    status = "incomplete" if plan["excluded_paths"] else "complete"
    return _review(
        plan["scope"], status, dependencies, gaps, evidence, observations, "none"
    )


def _review(scope, status, dependencies, gaps, evidence, observations, execution):
    return dict(
        schema="review/1",
        scope=scope,
        status=status,
        coverage=dict(required=status, dependencies=dependencies),
        limitations=gaps,
        execution=execution,
        evidence=evidence,
        observations=observations,
        findings=[],
        rejected=[],
    )
