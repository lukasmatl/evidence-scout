"""Synthetic join checks. See test_consumer_cli for production proof."""

import hashlib
import json

import pytest

from code_scout.impact.report import generate_impact_report
from code_scout.pipeline.scan import scan_workspace
from code_scout.verification import MemberRole, begin_attempt, begin_session, verify
from code_scout.verification.service import inspect_run
from tests.code_scout.verification.test_verification_sessions import _policy

from ..runtime.test_baseline import CASES, stage_case
from ..runtime.test_baseline import repo as repo


@pytest.mark.parametrize("case", CASES)
def test_join(repo, case, tmp_path):
    root, git, _ = repo
    _, template, before, after, diagnostic = stage_case(repo, case)
    (root / ".evidence-scout/code-scout").mkdir(parents=True)
    (root / ".evidence-scout/code-scout/config.yaml").write_text(
        "workspace:\n  id: workspace\n  name: Test\n"
        "repositories:\n  - id: workspace\n    path: .\n"
    )
    scan_workspace(str(root))
    impact = generate_impact_report(root, staged=True).to_dict()
    session = begin_session(
        workspace_root=tmp_path,
        repositories=(("api", "workspace", MemberRole.EDITABLE),),
        policy_path=_policy(tmp_path / "policy.toml", ("api",)),
        profile_id="default",
    )
    attempt = begin_attempt(workspace_root=tmp_path, session_id=session.id, label=case)
    run = verify(workspace_root=tmp_path, session_id=session.id, attempt_id=attempt.id)
    retained = inspect_run(workspace_root=tmp_path, run_id=run["run_id"])
    (gate,) = retained["gates"]
    assert gate["argv"] == ["true"]
    assert gate["behavior_report"] is None
    assert gate["candidate_digest"] == retained["candidate_digest"]
    assert retained["current_applicability"]["status"] == "matches"
    assert any(p["affected_entity"]["path"] == "index.ts" for p in impact["paths"])
    (delta,) = impact["changed_files"]
    assert delta["new_path"] == "pricing.ts"
    assert (
        delta["new_ranges"][0]["start_line"] == delta["new_ranges"][0]["end_line"] == 1
    )
    assert git("show", "HEAD:pricing.ts") == template % before
    assert git("show", ":pricing.ts") == template % after
    assert git("show", "HEAD:index.ts") == git("show", ":index.ts")
    selection = (git("rev-parse", "HEAD").strip(), git("ls-files", "--stage"))
    criterion, probe = {
        "T2": ("minimum-charge", "Compare price(45) against the 60-minute minimum"),
        "T3": ("return-shape", "Type-check index.ts:2 against both pricing revisions"),
    }[case]
    rule = {"criterion": criterion, "revision": 1, "next": probe}
    record = dict(
        selection=selection,
        producer="pricing.ts",
        consumer="index.ts",
        line=2,
        expectation=diagnostic,
        origin="synthetic",
        criterion=criterion,
    )
    bundle = join(selection, delta, rule, record)
    assert bundle["consumer_check"] == record
    assert bundle["delta"] == ("pricing.ts", 1, 1)
    assert bundle["criterion"] == criterion
    assert bundle["next"] == probe
    assert bundle == join(selection, delta, rule, record)
    revised = join(selection, delta, dict(rule, revision=2), record)
    assert revised["scope"] != bundle["scope"]
    assert revised["id"] != bundle["id"]
    for missing in (None, dict(record, selection=("other", "tree"))):
        assert join(selection, delta, rule, missing) == {"coverage": "unknown"}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def join(selection, delta, rule, record):
    """Fixture-only contract for one staged hunk and a recorded expectation."""
    if (
        not record
        or record["selection"] != selection
        or record["producer"] != delta["new_path"]
        or record["criterion"] != rule["criterion"]
    ):
        return {"coverage": "unknown"}
    (lines,) = delta["new_ranges"]
    anchor = (delta["new_path"], lines["start_line"], lines["end_line"])
    scope = digest(["fixture/1", selection, rule])
    return {
        "scope": scope,
        "id": digest([scope, anchor, record]),
        "delta": anchor,
        "consumer_check": record,
        "criterion": rule["criterion"],
        "next": rule["next"],
    }
