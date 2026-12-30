"""Admit ready work under the controller's workspace lock."""

import json
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path

from code_scout.verification import MemberRole, begin_attempt, begin_session
from scout_runner.coverage import bind_coverage, selected_profile
from scout_runner.policy import read_policy
from scout_runner.storage.journal import Journal, verification_directory
from scout_runner.stories import Plan


def admit(journal: Journal, config: Path, plan: Plan) -> tuple[str, str]:
    snapshot = journal.snapshot()
    store = verification_directory(snapshot)
    run = snapshot["runs"][0]
    workspace = Path(run["workspace"])
    config_path = workspace / config
    config_hash = sha256(config_path.read_bytes()).hexdigest()
    if config_hash != run["config_hash"] or plan.source_hash != run["input_hash"]:
        raise ValueError("run input mismatch")
    policy = read_policy(workspace, config)
    policy_hash = sha256(policy.policy.read_bytes()).hexdigest()
    bindings = bind_coverage(plan, policy, selected_profile(policy))
    rows = journal.snapshot()["stories"]
    accepted = frozenset(r["story_id"] for r in rows if r["state"] == "accepted")
    if len(accepted) != len(rows):
        raise ValueError("unfinished attempt")
    ready = plan.ready(accepted, frozenset())
    if not ready:
        raise ValueError("no ready story")
    story = ready[0]
    members = tuple(
        (name, path.relative_to(workspace).as_posix(), role)
        for roots, role in (
            (policy.repositories, MemberRole.EDITABLE),
            (policy.references, MemberRole.REFERENCE),
        )
        for name, path in roots
    )
    hashes = json.dumps(
        dict(
            plan=plan.source_hash,
            config=config_hash,
            policy=policy_hash,
            criteria=[asdict(item) for item in bindings if item.story_id == story.id],
        )
    )
    with journal.transition(f"session.intent.{story.id}", "session.intent") as cursor:
        if cursor.execute("SELECT cancel_requested FROM runs").fetchone()[0]:
            raise ValueError("cancelled")
        cursor.execute(
            """INSERT INTO stories(run_id,story_id,ordinal,state,input_hashes)
            VALUES(?,?,?,'admitting',?)""",
            (journal.run_id, story.id, plan.stories.index(story), hashes),
        )
    if rows:
        session_id = rows[0]["session_id"]
        if json.loads(rows[0]["input_hashes"])["policy"] != policy_hash:
            raise ValueError("policy changed")
    else:
        session = begin_session(
            workspace_root=workspace,
            verification_dir=store,
            repositories=members,
            policy_path=policy.policy,
            profile_id=policy.profile,
        )
        with journal.transition("session.started", "session.started") as cursor:
            cursor.execute(
                "UPDATE stories SET session_id=? WHERE story_id=?",
                (session.id, story.id),
            )
        if session.frozen_policy_digest != policy_hash:
            raise ValueError("policy changed during admission")
        session_id = session.id
    with journal.transition(f"attempt.intent.{story.id}", "attempt.intent") as cursor:
        if cursor.execute("SELECT cancel_requested FROM runs").fetchone()[0]:
            raise ValueError("cancelled")
    attempt = begin_attempt(
        workspace_root=workspace,
        verification_dir=store,
        session_id=session_id,
        label=story.id,
    )
    with journal.transition(f"attempt.started.{story.id}", "attempt.started") as cursor:
        cursor.execute(
            "UPDATE stories SET session_id=?,attempt_id=?,state='active' "
            "WHERE story_id=?",
            (session_id, attempt.id, story.id),
        )
    return session_id, attempt.id
