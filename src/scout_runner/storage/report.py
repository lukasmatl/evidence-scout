"""Engineering outcomes from a single committed snapshot."""

import json
from collections import Counter
from datetime import datetime


def summarize(run: dict) -> dict:
    states = {s["story_id"]: s["state"].lower() for s in run["stories"]}
    turns = run["turns"]
    totals = Counter(t["story_id"] for t in turns)
    failures = {e["launch_id"]: json.loads(e["gate_ids"]) for e in run["evidence"]}

    def metrics(rows, inherited):
        attempts = Counter(t["story_id"] for t in rows)
        accepted = [s for s in attempts if states[s] == "accepted"]
        first = sum(totals[s] == 1 for s in accepted)
        costs = [t["cost_usd"] for t in rows if t["cost_usd"] is not None]
        cost = sum(costs) if rows and len(costs) == len(rows) else None
        durations = [
            (
                datetime.fromisoformat(t["ended"])
                - datetime.fromisoformat(t["started"])
            ).total_seconds()
            for t in rows
            if t["started"] and t["ended"]
        ]
        return dict(
            started=len(attempts),
            inherited=inherited,
            accepted=len(accepted),
            repaired=len(accepted) - first,
            blocked=sum(states[s] == "blocked" for s in attempts),
            failed=sum(states[s] == "failed" for s in attempts),
            cancelled=sum(states[s] == "cancelled" for s in attempts),
            first_turn_acceptance=first / len(attempts) if attempts else None,
            turns=len(rows),
            turns_per_accepted_story=len(rows) / len(accepted) if accepted else None,
            duration_seconds=sum(durations) if len(durations) == len(rows) else None,
            gate_failure_ids=sorted(
                {gate for t in rows for gate in failures.get(t["launch_id"], [])}
            ),
            cost_coverage=dict(reported=len(costs), total=len(rows)),
            cost_usd=cost,
            cost_per_accepted_story=cost / len(accepted)
            if accepted and cost is not None
            else None,
        )

    inherited = set(run.get("inherited", []))
    inherited.update(s for s, state in states.items() if state == "inherited")
    return dict(
        progress=run.get("progress"),
        run_id=run["id"],
        status=run["status"],
        final_receipt=run["final_receipt"],
        iterations=run["iterations"],
        iteration_gap=run["iteration_gap"],
        aggregate=metrics(turns, len(inherited)),
        providers={
            name: metrics([t for t in turns if t["provider"] == name], 0)
            for name in sorted({t["provider"] for t in turns})
        },
    )


def progress(inputs, stories, iterations, limit):
    from pathlib import Path

    from scout_runner.stories import read_plan

    states = {row["story_id"]: row["state"].lower() for row in stories}
    selected = set(inputs.get("inherited", []))
    selected.update(row[0] for row in inputs["queue"])
    done = selected.intersection(inputs.get("inherited", []))
    done.update(s for s in selected if states.get(s) in {"accepted", "inherited"})
    pending = selected - done
    dependencies = inputs.get("dependencies", inputs.get("blockers", {}))
    unmet = {s: sorted(set(dependencies.get(s, [])) - done) for s in sorted(pending)}
    drift = None
    if "source_hash" in inputs:
        try:
            drift = read_plan(Path(inputs["plan"])).source_hash != inputs["source_hash"]
        except (OSError, ValueError):
            drift = True
    return dict(
        display=f"{len(done)}/{len(selected)} [{iterations}/{limit or '∞'}]",
        total=len(selected),
        stale_total=inputs.get("total", len(selected)) != len(selected),
        tracker_drift=drift,
        completed=len(done),
        remaining=len(pending),
        active=sum(states.get(s) in {"active", "running", "reserved"} for s in pending),
        failed=sum(states.get(s) == "failed" for s in pending),
        blocked=sum(bool(unmet[s]) or states.get(s) == "blocked" for s in pending),
        unmet_dependencies={s: ids for s, ids in unmet.items() if ids},
        outstanding_gate_ids=inputs.get("gate_ids", []) if pending else [],
    )


def run_directory(run_id, *, create):
    from pathlib import Path

    from scout_core.storage import storage_path

    return storage_path(
        "scout-runner", "runs", str(run_id), workspace=Path.cwd(), create=create
    )


def local_report(run_id, summary, *, save):
    import hashlib
    import os
    from pathlib import Path

    directory = run_directory(run_id, create=save)
    path = directory / "report.json"
    workspace = hashlib.sha256(os.fsencode(Path.cwd())).hexdigest()
    if save:
        report = {
            key: summary[key]
            for key in ("run_id", "status", "iterations", "iteration_gap", "aggregate")
        }
        report["aggregate"] = dict(report["aggregate"])
        report["aggregate"].pop("gate_failure_ids", None)
        data = dict(workspace=workspace, report=report)
        with path.open("x") as stream:
            json.dump(data, stream)
        return report

    if path.is_symlink() or not path.is_file():
        raise ValueError("Invalid saved report")
    data = json.loads(path.read_bytes())
    match data:
        case {"workspace": identity, "report": {"run_id": saved_id} as report} if (
            identity == workspace and saved_id == str(run_id)
        ):
            return report
        case _:
            raise ValueError("Saved report identity mismatch")
