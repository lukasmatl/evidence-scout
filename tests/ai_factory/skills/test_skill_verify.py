import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from ai_factory.skills.skill_tickets import criterion_text, encode
from ai_factory.skills.skill_verify import assess_verification, sha256


def packet(root, *, local, overrides=None):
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
    entry.update(overrides or {})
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
        (Path(__file__).parents[1] / "fixtures/baseline/raw.json").read_text()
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
    (tmp_path / ".evidence-scout/code-scout").mkdir(parents=True)
    (tmp_path / ".evidence-scout/code-scout/colibri-session.json").write_bytes(
        encode(state)
    )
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


def test_mapped_scenario_native_controls(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", f"{Path(sys.executable).parent}:{os.environ['PATH']}")
    workspace = tmp_path / "workspace"
    fixture = Path(__file__).parents[2] / "code_scout/fixtures/change-verification"
    subprocess.run(["sh", str(fixture / "bootstrap.sh"), str(workspace)], check=True)

    def invoke(*args, expected=0):
        argv = ["code-scout", *args, "--workspace", str(workspace), "--format", "json"]
        result = subprocess.run(argv, capture_output=True, text=True)
        print(f"{shlex.join(argv)} -> {result.returncode}")
        assert result.returncode == expected, (result.stdout, result.stderr)
        return json.loads(result.stdout)

    session = invoke(
        "change",
        "session",
        "begin",
        "--repo",
        "api=api",
        "--repo",
        "client=client",
        "--reference-repo",
        "schemas=schemas",
        "--policy",
        "behavior-verification.toml",
        "--profile",
        "demo",
    )
    change = invoke("change", "begin", "US-1", "--session", session["session_id"])
    for member in ("api", "client"):
        path = workspace / member / "src/state.txt"
        path.write_bytes(path.read_bytes() + b"contract=ready\n")
    state = dict(
        pending=None,
        change=dict(
            change_id=change["change_id"],
            session_id=session["session_id"],
            before_checkpoint_id=change["before_checkpoint_id"],
            label="US-1",
        ),
        session=session,
        request=dict(policy="behavior-verification.toml", profile="demo"),
    )
    (workspace / ".evidence-scout/code-scout/colibri-session.json").write_bytes(
        encode(state)
    )
    mapping = dict(
        success_rule='{"kind":"behavior-scenario","scenario_id":"price"}',
        review_requirement="Review observed scenario",
        gate={"id": "behavior-compare", "scope": "workspace"},
    )
    digest = packet(tmp_path, local=False, overrides=mapping)
    capture = tmp_path / "capture.json"
    review = tmp_path / "review.json"
    note = tmp_path / "decision.txt"
    note.write_text("Reviewed price behavior independently.")
    candidate = workspace / "outputs/price.json"
    valid = candidate.read_bytes()

    def verify(expected=0):
        run = invoke("change", "verify", change["change_id"], expected=expected)
        capture.write_bytes(encode(run))
        receipt = invoke("change", "evidence", run["run_id"])
        assert [gate["exit_code"] for gate in receipt["gates"][:3]] == [0, 0, 0]
        return receipt

    def approved(receipt):
        ref = receipt["gates"][-1]["behavior_report"]
        return dict(
            actor="reviewer",
            decision="approve",
            criterionMapDigest=digest,
            **{
                key: receipt[key]
                for key in ("run_id", "candidate_digest", "policy_digest")
            },
            observations=[
                dict(
                    criterion_id="AC-1",
                    criterion_digest="a" * 64,
                    evidence_type="gate",
                    tool_version="review-v1",
                    scope="workspace",
                    path=note.name,
                    sha256=sha256(note.read_bytes()),
                    result="met",
                    scenario_id="price",
                    behavior_artifact_sha256=ref["sha256"],
                )
            ],
        )

    def assess(expected, decision=None):
        argv = [
            sys.executable,
            "-m",
            "ai_factory.skills.skill_tools",
            "assess-verification",
            "--workspace",
            str(workspace),
            "--story",
            "US-1",
            "--packet",
            str(tmp_path),
            "--map-digest",
            digest,
            "--capture",
            str(capture),
        ]
        if decision is not None:
            review.write_bytes(encode(decision))
            argv += [
                "--review",
                str(review),
                "--review-digest",
                sha256(review.read_bytes()),
            ]
        result = subprocess.run(argv, capture_output=True, text=True)
        print(f"{shlex.join(argv)} -> {result.returncode}")
        assert result.returncode == expected, (result.stdout, result.stderr)
        report = json.loads(result.stdout)
        assert report["criteria"][0]["id"] == "AC-1"
        return report

    receipt = verify()
    decision = approved(receipt)
    assert assess(1)["criteria"][0]["status"] == "unobserved"
    assert assess(0, decision)["criteria"][0]["humanReviewRequired"]
    for field, value in (
        ("criterion_digest", "d" * 64),
        ("scenario_id", "other"),
        ("behavior_artifact_sha256", "d" * 64),
        ("result", "failed"),
    ):
        assess(
            1,
            {
                **decision,
                "observations": [{**decision["observations"][0], field: value}],
            },
        )
    assess(1, {**decision, "observations": decision["observations"] * 2})
    for field in ("run_id", "policy_digest", "candidate_digest"):
        assess(1, {**decision, field: "unrelated"})
    digest = packet(
        tmp_path, local=False, overrides={**mapping, "criterion_digest": "d" * 64}
    )
    assess(1, {**decision, "criterionMapDigest": digest})
    digest = packet(
        tmp_path,
        local=False,
        overrides={
            **mapping,
            "success_rule": '{"kind":"behavior-scenario","scenario_id":"unrelated"}',
        },
    )
    assess(1, {**decision, "criterionMapDigest": digest})
    digest = packet(tmp_path, local=False, overrides=mapping)
    candidate.write_text('{"price":125}')
    assess(1, decision)
    failed = verify(expected=1)
    assert assess(1, approved(failed))["criteria"][0]["status"] == "failed"
    candidate.write_bytes(valid)


@pytest.mark.parametrize(
    "mutation",
    [
        "missing",
        "duplicate-scenario",
        "duplicate-report",
        "optional",
        "wrong-run",
        "bad-digest",
    ],
)
def test_scenario_evidence_rejects_unqualified_reports(mutation):
    from ai_factory.skills.skill_verify import scenario_evidence

    identity = dict(run_id="run", candidate_digest="c" * 64, policy_digest="p" * 64)
    behavior = dict(
        **identity,
        gate_id="behavior",
        passed=True,
        observations=[dict(scenario_id="price", passed=True)],
        checks=[dict(scenario_id="price", assertion_id="price-document", passed=True)],
    )
    if mutation == "duplicate-scenario":
        behavior["observations"] *= 2
    if mutation == "wrong-run":
        behavior["run_id"] = "unrelated"
    data = json.dumps(behavior, sort_keys=True).encode()
    ref = dict(
        name="gates/behavior.behavior.json", sha256=sha256(data), size_bytes=len(data)
    )
    if mutation == "bad-digest":
        ref["sha256"] = "a" * 64
    reports = [] if mutation == "missing" else [behavior]
    if mutation == "duplicate-report":
        reports *= 2
    args = (
        {"gate": {"id": "behavior", "scope": "workspace"}},
        "price",
        dict(scenario_id="price", behavior_artifact_sha256=ref["sha256"], result="met"),
        {"behavior": dict(required=mutation != "optional", behavior_report=True)},
        {"behavior": dict(scope="workspace", behavior_report=ref)},
        {ref["name"]: ref},
        dict(**identity, behavior_reports=reports),
    )
    if mutation.startswith("duplicate"):
        with pytest.raises(ValueError, match="Duplicate identifier"):
            scenario_evidence(*args)
    else:
        assert scenario_evidence(*args)[0] == "unobserved"
