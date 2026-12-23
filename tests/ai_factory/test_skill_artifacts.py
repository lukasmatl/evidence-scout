import json
import subprocess
import sys

import pytest

from ai_factory.skills.skill_artifacts import artifact_digest, validate_artifact
from ai_factory.skills.skill_input import sha256
from ai_factory.skills.skill_policy import pinned_policy_steps

MARKDOWN = b"# Disposable fixture\n"
CRITERION = {
    "observable_requirement": "Read a label",
    "success_rule": "Check label bytes",
    "evidence_type": "gate",
    "gate": {"id": "label", "scope": "labels"},
    "review_requirement": "Inspect native gate outcome",
}


def artifact(root, identifier, kind, content, revision=1, supersedes=None):
    path = root / f"r{revision}" / f"{identifier}.json"
    path.parent.mkdir(exist_ok=True)
    record = {
        "id": identifier,
        "kind": kind,
        "schema_version": 1,
        "revision": revision,
        "supersedes": supersedes,
        "markdown_digest": sha256(MARKDOWN),
        "provenance": ["Generated locally"],
        "content": content,
    }
    digest = artifact_digest(record)
    record.update(
        digest=digest,
        state="approved",
        approval={
            "digest": digest,
            "actor": "fixture-only-reviewer",
            "date": "2026-12-15",
            "answer": "Approve fixture",
        },
    )
    path.write_text(json.dumps(record))
    path.with_suffix(".md").write_bytes(MARKDOWN)
    return path, digest


def run(*args):
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "ai_factory.skills.skill_tools",
            "validate-artifact",
            *map(str, args),
        ],
        capture_output=True,
        text=True,
        check=False,
    )


def test_history_and_diagnostics(tmp_path):
    path, digest = artifact(tmp_path, "AC-1", "criterion", CRITERION)
    next_path, second = artifact(
        tmp_path,
        "AC-1",
        "criterion",
        CRITERION,
        2,
        digest,
    )
    result = run(path, next_path)
    assert result.returncode == 0
    assert json.loads(result.stdout) == {
        "id": "AC-1",
        "revision": 2,
        "digest": second,
    }
    for args, diagnostic in [
        ([], "Each history requires at least one revision"),
        ([path, path], "wrong ID or revision"),
        ([next_path], "wrong ID or revision"),
        ([path, "--related-history"], "Each history requires at least one revision"),
    ]:
        result = run(*args)
        assert result.returncode == 1
        assert not result.stdout
        assert diagnostic in result.stderr
    broken, _ = artifact(tmp_path, "AC-1", "criterion", CRITERION, 2, "0" * 64)
    assert "broken supersession" in run(path, broken).stderr
    invalid, _ = artifact(
        tmp_path,
        "AC-INVALID",
        "criterion",
        {**CRITERION, "evidence_type": "unsupported"},
    )
    assert "/content/evidence_type must be equal to one of the allowed values" in (
        run(invalid).stderr
    )
    record = json.loads(path.read_text())
    path.write_text(json.dumps({**record, "approval": None}))
    assert "/approval must be object" in run(path).stderr
    path.write_text(
        json.dumps(
            {
                **record,
                "approval": {
                    **record["approval"],
                    "digest": "0" * 64,
                },
            }
        )
    )
    assert "approval mismatch" in run(path).stderr
    path.write_text(json.dumps(record))
    path.with_suffix(".md").write_text("tampered")
    assert "content digest mismatch" in run(path).stderr


def test_acceptance_related_history(tmp_path):
    criterion, criterion_digest = artifact(tmp_path, "AC-1", "criterion", CRITERION)
    spec, spec_digest = artifact(
        tmp_path,
        "SPEC-1",
        "specification",
        {
            "title": "Label fixture",
            "requirements": [
                {
                    "id": "REQ-1",
                    "actor": "reader",
                    "behavior": "Read label",
                    "outcome": "Find text",
                    "non_goals": ["Writing"],
                    "constraints": ["Local"],
                    "examples": ["Label"],
                    "criteria": ["AC-1"],
                }
            ],
        },
    )
    story, story_digest = artifact(
        tmp_path,
        "US-1",
        "story",
        {
            "spec_id": "SPEC-1",
            "spec_digest": spec_digest,
            "requirements": ["REQ-1"],
            "dependencies": [],
            "allowed_repositories": ["labels"],
            "allowed_paths": ["labels/"],
            "test_seams": ["Label reader"],
            "criteria": ["AC-1"],
            "risk_tier": "low",
        },
    )
    entry = {k: v for k, v in CRITERION.items() if k != "observable_requirement"}
    mapping, map_digest = artifact(
        tmp_path,
        "MAP-1",
        "criterion_map",
        {
            "story_digest": story_digest,
            "spec_digest": spec_digest,
            "entries": [
                {**entry, "criterion_id": "AC-1", "criterion_digest": criterion_digest}
            ],
        },
    )
    candidate, policy = sha256(b"candidate"), sha256(b"policy")
    receipt_content = {
        "session_id": "session-fixture",
        "change_id": "change-fixture",
        "run_id": "run-fixture",
        "checkpoint_id": "checkpoint-fixture",
        "gate_id": "label",
        "scope": "labels",
        "candidate": candidate,
        "policy_digest": policy,
        "outcome": "passed",
        "applicable": True,
        "observation": "Label bytes matched",
        "limits": "Fixture only",
    }
    receipt, _ = artifact(tmp_path, "RCPT-1", "receipt_reference", receipt_content)
    stale, _ = artifact(
        tmp_path,
        "RCPT-2",
        "receipt_reference",
        {**receipt_content, "applicable": False},
    )
    acceptance, digest = artifact(
        tmp_path,
        "ACC-1",
        "acceptance",
        {
            "story_digest": story_digest,
            "spec_digest": spec_digest,
            "criterion_map_digest": map_digest,
            "candidate": candidate,
            "policy_digest": policy,
            "receipt_ids": ["run-fixture"],
            "criteria": [
                {
                    "criterion_id": "AC-1",
                    "status": "met",
                    "receipt_ids": ["run-fixture"],
                    "observation": "Fixture passed",
                    "review": "fixture-only-reviewer",
                }
            ],
            "decision": "accepted",
            "unresolved_gaps": [],
        },
    )
    related = [[story], [spec], [mapping], [criterion]]
    assert validate_artifact([acceptance], [*related, [receipt]])["digest"] == digest
    with pytest.raises(ValueError, match="Inapplicable criterion receipt"):
        validate_artifact([acceptance], [*related, [stale]])
    with pytest.raises(ValueError, match="Duplicate identifier"):
        validate_artifact([acceptance], [*related, [receipt], [receipt]])
    record = json.loads(spec.read_text())
    spec.write_text(json.dumps({**record, "state": "draft", "approval": None}))
    with pytest.raises(ValueError, match="Approved input identity mismatch"):
        validate_artifact([acceptance], [*related, [receipt]])


def test_policy_pin():
    raw = b"""[profiles.fixture]
[[profiles.fixture.steps]]
id = "label"
scope = "repository"
repository = "labels"
argv = [
  "never-run-fixture", # Captured argument
]
"""
    assert pinned_policy_steps(raw, sha256(raw), "fixture") == [
        {
            "id": "label",
            "scope": "repository",
            "required": True,
            "repositories": ["labels"],
            "argv": ["never-run-fixture"],
        }
    ]
    with pytest.raises(ValueError, match="Policy changed"):
        pinned_policy_steps(raw, "0" * 64, "fixture")
