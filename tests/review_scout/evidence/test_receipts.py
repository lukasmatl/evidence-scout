import json
import shutil
from uuid import uuid4

from scout_core.storage import run_directory

import pytest

from code_scout.pipeline.scan import scan_workspace
from code_scout.verification import MemberRole, begin_attempt, begin_session, verify
from review_scout.planning.receipts import adapt, inspect_receipt
from tests.code_scout.verification.test_verification_sessions import _policy

from ..runtime.test_baseline import repo as repo
from ..runtime.test_baseline import stage_case


def test_store(repo, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    case = "T2"
    root, git, _ = repo
    stage_case(repo, case)
    (root / ".evidence-scout/code-scout").mkdir(parents=True)
    (root / ".evidence-scout/code-scout/config.yaml").write_text(
        "workspace:\n  id: workspace\n  name: Test\n"
        "repositories:\n  - id: workspace\n    path: .\n"
    )
    scan_workspace(str(root))
    session = begin_session(
        workspace_root=tmp_path,
        repositories=(("api", "workspace", MemberRole.EDITABLE),),
        policy_path=_policy(tmp_path / "policy.toml", ("api",)),
        profile_id="default",
    )
    attempt = begin_attempt(workspace_root=tmp_path, session_id=session.id, label=case)
    run = verify(workspace_root=tmp_path, session_id=session.id, attempt_id=attempt.id)
    receipt = inspect_receipt(tmp_path, run["run_id"])
    assert receipt["members"][0]["id"] == "api"
    assert receipt["status"] == "complete", receipt["limitations"]
    assert "argv" not in json.dumps(receipt)
    (root / "pricing.ts").write_text("changed")
    assert inspect_receipt(tmp_path, run["run_id"])["applicability"] == "historical"
    candidate = (
        tmp_path
        / ".evidence-scout/code-scout/verification/runs"
        / run["run_id"]
        / "candidate.json"
    )
    original = candidate.read_bytes()
    runner = uuid4()
    store = run_directory(tmp_path, runner, create=True) / "verification"
    shutil.copytree(candidate.parents[2], store)
    retained = store / "runs" / run["run_id"] / "candidate.json"
    assert inspect_receipt(tmp_path, run["run_id"], runner) == inspect_receipt(tmp_path, run["run_id"])
    retained.write_bytes(original + b" ")
    assert inspect_receipt(tmp_path, run["run_id"], runner)["status"] == "incomplete"
    retained.unlink()
    assert inspect_receipt(tmp_path, run["run_id"], runner)["status"] == "incomplete"
    candidate.write_bytes(original + b" ")
    assert inspect_receipt(tmp_path, run["run_id"])["status"] == "incomplete"
    candidate.unlink()
    legacy = tmp_path / ".code-scout/verification/runs" / run["run_id"]
    legacy.mkdir(parents=True)
    source = legacy / "candidate.json"
    source.write_bytes(original)
    candidate.symlink_to(source)
    assert inspect_receipt(tmp_path, run["run_id"])["status"] == "incomplete"
    candidate.unlink()
    assert inspect_receipt(tmp_path, run["run_id"])["gates"] == []


def test_members():
    candidate = dict(
        id="c",
        workspace_digest="d",
        member_digests=[["a", "1"], ["b", "2"]],
        members=[dict(id="a", content_digest="1"), dict(id="b", content_digest="2")],
    )
    run = dict(
        run_id="r",
        session_id="s",
        attempt_id="t",
        checkpoint_id="c",
        candidate_digest="d",
        policy_digest="p",
        outcome="FAILED",
        checkpoint_blobs=[],
        current_applicability={"status": "matches"},
        gates=[
            dict(
                id="g",
                candidate_digest="d",
                repository_ids=["b"],
                outcome="FAIL",
                evidence_complete=True,
            )
        ],
    )
    assert adapt(run, candidate)["status"] == "complete"
    assert (
        adapt(
            dict(run, current_applicability={"status": "different", "reason": "rules"}),
            candidate,
        )["applicability"]
        == "historical"
    )
    run.pop("current_applicability")
    assert adapt(run, candidate)["applicability"] == "unknown"
    candidate["members"].pop()
    assert adapt(run, candidate)["missing_members"] == ["b"]
    with pytest.raises(ValueError):
        adapt(run, dict(candidate, id="corrupt"))
