import json
import subprocess
import sys
from pathlib import Path

import pytest

from ai_factory.skills.skill_tickets import criterion_text, encode
from ai_factory.skills.skill_verify import assess_verification, sha256


def packet(root, *, local):
    entry = dict(
        story_id="US-1",
        criterion_id="AC-1",
        criterion_digest="a" * 64,
        observable_requirement="Label",
        success_rule='{"kind":"file-exists","path":"label"}' if local else "Pass",
        evidence_type="inspection" if local else "gate",
        review_requirement="Verify local file evidence"
        if local
        else "Inspect native gate outcome",
        gate=None if local else {"id": "test", "scope": "workspace"},
        requirements=["REQ-1"],
    )
    prd = encode(
        {"userStories": [{"id": "US-1", "acceptanceCriteria": [criterion_text(entry)]}]}
    )
    (root / "prd.json").write_bytes(prd)
    mapping = dict(prd_sha256=sha256(prd), spec_digest="b" * 64, entries=[entry])
    digest = sha256(encode(mapping))
    (root / "criterion-map.json").write_bytes(
        encode(
            {
                **mapping,
                "approval": {
                    "decision": "approve",
                    "actor": "reviewer",
                    "digest": digest,
                },
            }
        )
    )
    return digest


def test_recorded_missing_arguments():
    baseline = json.loads(
        (Path(__file__).parent / "fixtures/baseline/raw.json").read_text()
    )["helper-assess-verification"]
    result = subprocess.run(
        [sys.executable, "-m", "ai_factory.skills.skill_tools", *baseline["argv"]],
        capture_output=True,
    )
    assert (result.returncode, result.stdout.decode(), result.stderr.decode()) == (
        baseline["exit"],
        baseline["stdout"],
        baseline["stderr"],
    )


def test_local(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    digest = packet(tmp_path, local=True)

    def assess():
        return assess_verification(tmp_path, "US-1", tmp_path, digest, "local")

    assert assess()["acceptance"] == "blocked"
    (tmp_path / "label").write_text("hello")
    assert assess()["acceptance"] == "accepted"
    (tmp_path / "label").unlink()
    (tmp_path / "label").symlink_to(tmp_path / "prd.json")
    assert assess()["acceptance"] == "blocked"


@pytest.mark.parametrize(
    "mutation", ["none", "stale", "exit", "json", "reference", "missing", "capture"]
)
def test_native(tmp_path, monkeypatch, mutation):
    digest = packet(tmp_path, local=False)
    policy = (
        b'[[profiles.dev.steps]]\nid="test"\nscope="workspace"\n'
        b'repositories=["repo"]\nargv=["test"]\n'
    )
    (tmp_path / "policy.toml").write_bytes(policy)
    identity = dict(
        session_id="session",
        attempt_id="change",
        run_id="run",
        scope="task",
        candidate_digest="c" * 64,
        policy_digest=sha256(policy),
        checkpoint_id="checkpoint",
        outcome="VERIFIED",
    )
    state = dict(
        pending=None,
        change=dict(
            change_id="change",
            session_id="session",
            before_checkpoint_id="before",
            label="US-1",
        ),
        session=dict(session_id="session", policy_digest=sha256(policy)),
        request=dict(policy="policy.toml", profile="dev"),
    )
    (tmp_path / ".code-scout").mkdir()
    (tmp_path / ".code-scout/colibri-session.json").write_bytes(encode(state))
    capture = tmp_path / "capture.json"
    capture.write_bytes(
        encode(
            {**identity, "checkpoint_id": "wrong"}
            if mutation == "capture"
            else identity
        )
    )
    refs = {
        stream: dict(
            name=f"gates/test.{stream}.log",
            sha256=sha256(b""),
            size_bytes=0,
            original_size_bytes=0,
            truncated=False,
        )
        for stream in ("stdout", "stderr")
    }
    gate = dict(
        id="test",
        scope="workspace",
        repository_ids=["repo"],
        argv=["test"],
        required=True,
        candidate_digest=identity["candidate_digest"],
        outcome="PASS",
        exit_code=0,
        evidence_complete=True,
        **refs,
    )
    receipt = dict(
        schema_version=1,
        **identity,
        impact={"task_window": {"before_checkpoint_id": "before"}},
        gates=[gate],
        artifacts=list(refs.values()),
        result=dict(
            outcome="VERIFIED", required_gate_count=1, required_gate_pass_count=1
        ),
        current_applicability={
            "status": "changed" if mutation == "stale" else "matches"
        },
    )
    if mutation == "reference":
        gate["stdout"] = {**refs["stdout"], "sha256": "d" * 64}
    if mutation == "missing":
        receipt["artifacts"] = []
    show = dict(
        attempt=dict(
            id="change",
            session_id="session",
            before_checkpoint_id="before",
            label="US-1",
            lifecycle="active",
        ),
        runs=[
            {
                "run_id": "run",
                "outcome": "VERIFIED",
                "current_applicability": {"status": "matches"},
            }
        ],
    )
    executable = tmp_path / "code-scout"
    executable.write_text(
        f"#!{sys.executable}\nimport sys\nassert sys.argv[1] == 'change'\n"
        f"assert sys.argv[4:] == ['--workspace', {str(tmp_path)!r}, "
        "'--format', 'json']\n"
        f"print({('{' if mutation == 'json' else json.dumps(receipt))!r} "
        f"if sys.argv[2] == 'evidence' else {json.dumps(show)!r})\n"
        f"sys.exit({1 if mutation == 'exit' else 0})\n"
    )
    executable.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    report = assess_verification(tmp_path, "US-1", tmp_path, digest, capture=capture)
    assert report["acceptance"] == ("accepted" if mutation == "none" else "blocked"), (
        report
    )
