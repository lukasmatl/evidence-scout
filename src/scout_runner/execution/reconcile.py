"""Recover a pending finish from its durable Scout run."""

import json
import os
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID

from code_scout.verification import show_attempt, show_session
from scout_core.storage import initialize_workspace_directory
from scout_runner.evidence.completion import complete
from scout_runner.policy import read_policy
from scout_runner.storage.journal import (
    _connect,
    open_journal,
    pause_control,
    verification_directory,
)
from scout_runner.stories import parse_plan, read_plan, select_range


def resume(root: Path, run_id: UUID, *, preview=False) -> int:
    result = {
        "last_receipt": None,
        "pending_action": None,
        "changed_files": [],
        "blocker": None,
    }
    try:
        with _connect(root, run_id, root=None, owner=True, preview=preview) as journal:
            return recover(root, journal, result, preview)
    except BlockingIOError as exc:
        from scout_runner.storage.journal import active_run, continue_live, read_status

        if (
            active_run(root) == run_id
            and read_status(root, run_id)["status"] == "suspended"
        ):
            if preview:
                result["pending_action"] = "continue_live"
                print(json.dumps(result))
            else:
                continue_live(root, run_id)
            return 0
        if not preview:
            raise ValueError("writer lock held") from exc
        result["blocker"] = "writer lock held"
    except Exception as exc:
        if not preview:
            raise
        result["blocker"] = str(exc)
    print(json.dumps(result))
    return 3


def recover(root, journal, result, preview):
    snapshot = journal.snapshot()
    run = snapshot["runs"][0]
    if not preview:
        initialize_workspace_directory("scout-runner", Path(run["workspace"]))
    events = [
        row
        for row in snapshot["events"]
        if not row["type"].startswith("budget.")
        and row["type"]
        not in {
            "pause.requested",
            "paused",
            "resumed",
            "dispatch.started",
            "suspended",
            "continued",
        }
    ]
    for event in reversed(events):
        if event["type"] == "verify.result":
            result["last_receipt"] = json.loads(event["payload"])
            break
    if run["cancel_requested"]:
        raise ValueError("cancelled")
    for turn in snapshot["turns"]:
        if turn["outcome"] is None:
            pid = turn["process_identity"]
            if not pid:
                raise ValueError("ambiguous dispatch: missing writer identity")
            try:
                os.kill(int(pid), 0)
            except ProcessLookupError as exc:
                raise ValueError(
                    f"unconfirmed dispatch outcome for exited PID {pid}"
                ) from exc
            raise ValueError(f"PID {pid} present: cannot exclude PID reuse")
    plan, config, policy, rows, view, _ = checked_inputs(root, snapshot)
    if run["status"] == "delivered":
        if view["completion_receipt"] != json.loads(run["final_receipt"]):
            raise ValueError("receipt mismatch")
        result.update(last_receipt=view["completion_receipt"], pending_action="none")
        if preview:
            print(json.dumps(result))
        return 0
    events = [event for event in events if event["type"] != "review.result"]
    if [event["type"] for event in events[-2:]] == [
        "verify.result",
        "finish.intent",
    ]:
        candidate = json.loads(events[-2]["payload"])
        if events[-1]["operation_key"] != f"finish.{candidate['run_id']}":
            raise ValueError("unmatched finish intent")
        story = None
        if candidate["attempt_id"] is not None:
            matches = [
                row for row in rows if row["attempt_id"] == candidate["attempt_id"]
            ]
            if len(matches) != 1:
                raise ValueError("unknown attempt")
            story = matches[0]["story_id"]
        result["pending_action"] = (
            "finish_session" if story is None else "finish_attempt"
        )
    elif (
        events[-1]["type"] not in ("accepted", "repair.ready")
        and run["status"] != "paused"
    ):
        raise ValueError("no uniquely matching finish intent")
    else:
        result["pending_action"] = "continue"
    if preview:
        receipt = result["last_receipt"]
        if receipt:
            window = receipt["impact"]["task_window"]
            result["changed_files"] = sorted(
                {
                    str(
                        (Path(member["repository_root"]) / change[side]).relative_to(
                            root
                        )
                    )
                    for member in window["members"]
                    for change in member["changed_files"]
                    for side in ("old_path", "new_path")
                    if change[side]
                }
            )
        print(json.dumps(result))
        return 0
    if result["pending_action"].startswith("finish_"):
        complete(journal, config, story, retained=candidate)
        for event in journal.snapshot()["events"][len(snapshot["events"]) :]:
            print(json.dumps(dict(event, payload=json.loads(event["payload"]))))
        if story is None:
            return 0
    if run["status"] == "paused" and pause_control(journal, "resume") != "active":
        return 3
    from scout_runner.commands.cli import drive

    accepted = {
        row["story_id"]
        for row in journal.snapshot()["stories"]
        if row["state"] == "accepted"
    }
    offset = len(journal.snapshot()["events"])
    return drive(journal, plan, config, policy, accepted, offset)


def checked_inputs(root, snapshot):
    events = snapshot["events"]
    run = snapshot["runs"][0]
    if len(events) < 2 or events[1]["operation_key"] != "inputs":
        raise ValueError("missing pinned inputs")
    paths = json.loads(events[1]["payload"])
    config = Path(paths["config"]).relative_to(root)
    source = Path(paths["plan"]).read_bytes()
    plan = select_range(parse_plan(source), paths.get("task_range"))
    if (
        plan.source_hash != run["input_hash"]
        or sha256(config.read_bytes()).hexdigest() != run["config_hash"]
    ):
        raise ValueError("run inputs changed")
    from scout_runner.policy import choose

    policy = choose(
        read_policy(root, config, pinned=paths.get("timeout_seconds")),
        plan,
        **(paths.get("choice") or {}),
    )
    digest = sha256(policy.policy.read_bytes()).hexdigest()
    rows = snapshot["stories"]
    if not rows or any(
        json.loads(row["input_hashes"])["policy"] != digest for row in rows
    ):
        raise ValueError("missing or changed policy")
    session = rows[0]["session_id"]
    store = verification_directory(snapshot)
    view = show_session(workspace_root=root, verification_dir=store, session_id=session)
    if (
        view["session"]["id"] != session
        or view["session"]["frozen_policy_digest"] != digest
        or len(view["attempts"]) != len(rows)
        or {item["id"] for item in view["attempts"]}
        != {row["attempt_id"] for row in rows}
    ):
        raise ValueError("ambiguous session or attempts")
    for row in rows:
        attempt = show_attempt(
            workspace_root=root, verification_dir=store, attempt_id=row["attempt_id"]
        )["attempt"]
        if (
            row["session_id"] != session
            or attempt["session_id"] != session
            or attempt["id"] != row["attempt_id"]
            or attempt["label"] != row["story_id"]
        ):
            raise ValueError("attempt identity mismatch")
    return plan, config, policy, rows, view, source


def export_plan(root: Path, run_id: UUID, out: Path | None = None) -> None:
    from scout_core.storage import run_directory

    with open_journal(root, run_id) as journal:
        snapshot = journal.snapshot()
        run = snapshot["runs"][0]
        if run["status"] != "delivered" or not run["final_receipt"]:
            raise ValueError("unfinished session")
        plan, _, _, rows, view, source = checked_inputs(root, snapshot)
        if view["completion_receipt"] != json.loads(run["final_receipt"]):
            raise ValueError("receipt mismatch")
        accepted = {row["story_id"] for row in rows if row["state"] == "accepted"}
        if accepted != {story.id for story in plan.stories if not story.inherited}:
            raise ValueError("incomplete acceptance")
        document = json.loads(source)
        for story in document["userStories"]:
            if story["id"] in accepted:
                story["passes"] = True
        if out is None:
            out = run_directory(root, run_id, create=True) / "evidence.json"
        with NamedTemporaryFile(dir=out.parent) as staged:
            staged.write(json.dumps(document, indent=2, allow_nan=False).encode())
            staged.flush()
            read_plan(Path(staged.name))
            os.link(staged.name, out)
