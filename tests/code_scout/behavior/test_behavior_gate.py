from __future__ import annotations

import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

FIXTURE = Path(__file__).parents[1] / "fixtures/change-verification"


def cli(workspace, *args, expected=0):
    argv = [
        str(Path(sys.executable).with_name("code-scout")),
        *args,
        "--workspace",
        str(workspace),
        "--format",
        "json",
    ]
    result = subprocess.run(argv, capture_output=True, text=True)
    print(f"{shlex.join(argv)} -> {result.returncode}")
    assert result.returncode == expected, (result.stdout, result.stderr)
    return json.loads(result.stdout)


@pytest.mark.parametrize(
    ("case", "exit_code"),
    [
        ("pass", 0),
        ("difference", 1),
        ("invalid", 2),
        ("missing", 2),
        ("tampered", 2),
        ("fixture", 2),
        ("observer", 2),
        ("failed-health", 2),
        ("duplicate", 2),
        ("contradictory", 2),
        ("missing-result", 2),
    ],
)
def test_direct_comparison(tmp_path, case, exit_code):
    workspace = tmp_path / "workspace"
    shutil.copytree(FIXTURE / "behavior", workspace)
    candidate = workspace / "outputs/price.json"
    baseline = workspace / "reviewed/baseline.json"
    observer = workspace / "reviewed/observer.py"
    policy = workspace / "behavior.toml"
    if case == "difference":
        candidate.write_text('{"price":125}')
    elif case == "invalid":
        candidate.write_text('{"price":1,"price":2}')
    elif case == "missing":
        candidate.unlink()
    elif case == "tampered":
        baseline.write_bytes(baseline.read_bytes() + b" ")
    elif case == "fixture":
        (workspace / "reviewed/request.json").write_text("{}")
    elif case == "observer":
        observer.write_text("print('unreviewed')")
    elif case in {"failed-health", "duplicate", "contradictory", "missing-result"}:
        # Explicitly review a synthetic observer and bind its identity in the
        # baseline, so the structured-result checks are reached.
        bundle = json.loads(baseline.read_bytes())
        observation = bundle["observations"][0]
        if case == "failed-health":
            observation["health"]["price-document"] = False
        elif case == "contradictory":
            observation["document"] = '{"price":999}'
        observations = (
            [observation, observation] if case == "duplicate" else [observation]
        )
        if case == "missing-result":
            observations = []
        observer.write_text(f"print({json.dumps({'observations': observations})!r})")
        bundle["observer_sha256"] = hashlib.sha256(observer.read_bytes()).hexdigest()
        bundle["observations"][0]["health"]["price-document"] = True
        bundle["observations"][0]["document"] = candidate.read_text()
        old_digest = hashlib.sha256(baseline.read_bytes()).hexdigest()
        baseline.write_text(json.dumps(bundle))
        policy.write_text(
            policy.read_text().replace(
                old_digest, hashlib.sha256(baseline.read_bytes()).hexdigest()
            )
        )
    report = cli(
        workspace, "behavior", "compare", "--profile", "demo", expected=exit_code
    )
    assert report["passed"] is (exit_code == 0)
    if exit_code == 1:
        assert report["checks"][0]["differences"][0]["path"] == "/price"


@pytest.mark.parametrize("legacy", [False, True])
def test_native_behavior_gate(tmp_path, monkeypatch, legacy):
    workspace = tmp_path / "workspace"
    subprocess.run(["sh", str(FIXTURE / "bootstrap.sh"), str(workspace)], check=True)
    monkeypatch.setenv(
        "PATH",
        str(Path(sys.executable).parent) + ":" + os.environ["PATH"],
    )
    session = cli(
        workspace,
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
        "verification.toml" if legacy else "behavior-verification.toml",
        "--profile",
        "demo",
    )["session_id"]
    change = cli(workspace, "change", "begin", "US-007", "--session", session)[
        "change_id"
    ]
    for member in ("api", "client"):
        state = workspace / member / "src/state.txt"
        state.write_text(state.read_text() + "contract=ready\n")
    candidate = workspace / "outputs/price.json"
    if legacy:
        run = cli(workspace, "change", "verify", change)
        result = cli(workspace, "behavior", "diff", "--run", run["run_id"], expected=1)
        assert result["outcome"] == "VERIFIED"
        assert result["read_status"] == "unavailable"
        assert result["behavior_reports"] == []
        return
    historical = None
    for document, expected, verdict in [
        ('{"price":100}', 0, 0),
        ('{"price":125}', 1, 1),
        ('{"price":1,"price":2}', 2, 2),
    ]:
        candidate.write_text(document)
        if historical:
            drifted = cli(workspace, "behavior", "diff", "--run", historical)
            assert drifted["current_applicability"]["status"] == "different"
        run = cli(workspace, "change", "verify", change, expected=expected)
        assert [gate["exit_code"] for gate in run["gates"]] == [0, 0, 0, verdict]
        gate = run["gates"][-1]
        run_root = (
            workspace / ".evidence-scout/code-scout/verification/runs" / run["run_id"]
        )
        inspected = cli(workspace, "change", "evidence", run["run_id"])
        assert inspected["run_id"] == run["run_id"]
        before = {
            path.relative_to(workspace): (path.read_bytes(), path.stat().st_mode)
            for path in workspace.rglob("*")
            if path.is_file()
        }
        diff = cli(
            workspace,
            "behavior",
            "diff",
            "--run",
            run["run_id"],
            expected=1 if verdict == 2 else 0,
        )
        assert diff["run_id"] == run["run_id"]
        assert diff["outcome"] == run["outcome"]
        assert diff["current_applicability"]["status"] == "matches"
        assert before == {
            path.relative_to(workspace): (path.read_bytes(), path.stat().st_mode)
            for path in workspace.rglob("*")
            if path.is_file()
        }
        if verdict == 2:
            assert diff["read_status"] == "unavailable"
            assert not gate["evidence_complete"]
            assert gate["behavior_report"] is None
            continue
        record = gate["behavior_report"]
        assert record in run["artifacts"]
        report_path = run_root / record["name"]
        data = report_path.read_bytes()
        assert hashlib.sha256(data).hexdigest() == record["sha256"]
        report = json.loads(data)
        assert diff["behavior_reports"] == [report]
        assert diff["read_status"] == "available"
        historical = run["run_id"]
        text_args = [
            str(Path(sys.executable).with_name("code-scout")),
            "behavior",
            "diff",
            "--run",
            historical,
            "--workspace",
            str(workspace),
        ]
        human = subprocess.run(text_args, capture_output=True, text=True)
        print(f"{shlex.join(text_args)} -> {human.returncode}")
        assert human.returncode == 0
        assert historical in human.stdout
        assert run["outcome"] in human.stdout
        assert "matches" in human.stdout
        if verdict == 1:
            assert "/price" in human.stdout
            assert "100" in human.stdout and "125" in human.stdout
        assert report["run_id"] == run["run_id"]
        assert report["candidate_digest"] == run["candidate_digest"]
        assert report["policy_digest"] == run["policy_digest"]
        assert report["gate_id"] == gate["id"]
        assert report["observations"][0]["passed"] is (verdict == 0)
        assert (
            report["observations"][0]["actual"]["sha256"]
            == hashlib.sha256(candidate.read_bytes()).hexdigest()
        )
        report_path.write_bytes(data + b" ")
        corrupt = cli(workspace, "behavior", "diff", "--run", historical, expected=1)
        assert corrupt["read_status"] == "unavailable"
        assert "corrupt" in corrupt["error"]
        result = subprocess.run(
            [
                str(Path(sys.executable).with_name("code-scout")),
                "change",
                "evidence",
                run["run_id"],
                "--workspace",
                str(workspace),
                "--format",
                "json",
            ],
            capture_output=True,
        )
        print(f"tampered change evidence {run['run_id']} -> {result.returncode}")
        assert result.returncode != 0
        report_path.write_bytes(data)
        report_path.unlink()
        missing = cli(workspace, "behavior", "diff", "--run", historical, expected=1)
        assert "missing artifact" in missing["error"]
        report_path.write_bytes(data)
    missing = cli(workspace, "behavior", "diff", "--run", "run-missing", expected=1)
    assert missing["read_status"] == "unavailable"


@pytest.mark.parametrize(
    "case",
    [
        "complete",
        "missing",
        "malformed",
        "truncated",
        "contradictory",
        "write-error",
        "secret",
        "ordinary",
    ],
)
def test_mandatory_report_controls(tmp_path, monkeypatch, case):
    from dataclasses import replace

    from code_scout.verification.behavior.gate import compare_behavior
    from code_scout.verification.contracts import (
        CapturedFile,
        ResultInputs,
        WorkspaceCheckpoint,
        WorkspaceMember,
        reduce_result,
    )
    from code_scout.verification.execution import execute_frozen_profile
    from code_scout.verification.policy import parse_verification_policy
    from code_scout.verification.store import RunEvidenceError, RunEvidenceStore

    workspace = tmp_path / "workspace"
    shutil.copytree(FIXTURE / "behavior", workspace)
    policy_source = (FIXTURE / "behavior-verification.toml").read_bytes()
    profile = parse_verification_policy(policy_source).profiles["demo"]
    report = compare_behavior(workspace, profile="demo")
    stream = json.dumps(report, sort_keys=True, default=str)
    if case == "missing":
        stream = ""
    if case == "malformed":
        stream = '{"passed":true}'
    if case == "contradictory":
        report["passed"] = False
        stream = json.dumps(report, sort_keys=True)
    gate = replace(
        profile.gates[-1],
        argv=("python3", "-c", f"print({stream!r})"),
        behavior_report=case != "ordinary",
    )
    if case == "truncated":
        profile = replace(profile, limits=replace(profile.limits, stdout_bytes=32))
    if case == "secret":
        monkeypatch.setenv("DEMO_SECRET", report["observer_sha256"])
        profile = replace(
            profile,
            environment_allowlist=(*profile.environment_allowlist, "DEMO_SECRET"),
        )
    profile = replace(profile, gates=(gate,))
    members = tuple(
        WorkspaceMember(id=name, root=str(workspace / name))
        for name in profile.repositories
    )
    for member in members:
        Path(member.root).mkdir()
    files = tuple(
        CapturedFile(
            path.relative_to(workspace).as_posix(),
            hashlib.sha256(path.read_bytes()).hexdigest(),
            0o644,
            path.stat().st_size,
        )
        for path in workspace.rglob("*")
        if path.is_file()
    )
    checkpoint = WorkspaceCheckpoint(
        id="candidate", workspace_digest="candidate-digest", workspace_files=files
    )
    writer = RunEvidenceStore(workspace, profile.limits).begin(
        "run-control", checkpoint
    )
    if case == "write-error":
        original = writer.write_bytes

        def fail_report(name, source, **kwargs):
            if name.endswith(".behavior.json"):
                raise RunEvidenceError("injected evidence write failure")
            return original(name, source, **kwargs)

        monkeypatch.setattr(writer, "write_bytes", fail_report)
    execution = execute_frozen_profile(
        profile=profile,
        members=members,
        workspace_root=workspace,
        candidate=checkpoint,
        artifact_writer=writer,
        policy_digest=hashlib.sha256(policy_source).hexdigest(),
    )
    observed = execution.gates[0]
    reduced = reduce_result(ResultInputs(gates=execution.gates))
    expected = "VERIFIED" if case in {"complete", "ordinary"} else "ERROR"
    print(
        f"offline report control {case}: child={observed.exit_code}, "
        f"native={reduced.outcome.value}"
    )
    assert observed.exit_code == 0
    assert reduced.outcome.value == expected
    assert observed.stdout and observed.stderr
    assert (observed.behavior_report is not None) is (case == "complete")
    if case == "secret":
        assert (
            report["observer_sha256"].encode()
            not in (writer._temporary / observed.stdout["name"]).read_bytes()
        )
    writer.discard()
