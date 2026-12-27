"""Offline qualification of the first independently usable behavior milestone."""

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

from .test_behavior_gate import FIXTURE


def exercise(workspace, caller):
    subprocess.run(["sh", str(FIXTURE / "bootstrap.sh"), str(workspace)], check=True)

    def invoke(*args, expected=0, error=None):
        argv = [
            "code-scout",
            *args,
            "--workspace",
            str(workspace),
            "--format",
            "json",
        ]
        # The simulated agent invokes the public executable using a tool-like argv.
        command = ["sh", "-c", shlex.join(argv)] if caller == "shell" else argv
        result = subprocess.run(command, cwd=workspace, capture_output=True, text=True)
        print(f"{caller}: {shlex.join(argv)} -> {result.returncode}")
        assert result.returncode == expected, (result.stdout, result.stderr)
        if error:
            assert error in result.stderr
            return None
        return json.loads(result.stdout)

    preserved = {
        path: path.read_bytes()
        for path in [
            *workspace.glob("reviewed/*"),
            workspace / "behavior.toml",
            workspace / "behavior-verification.toml",
            workspace / "schemas/contract.txt",
            workspace / "api/src/legacy.txt",
        ]
    }
    dirty = {workspace / member / "src/state.txt": None for member in ("api", "client")}
    for path in dirty:
        dirty[path] = path.read_bytes()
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
    )["session_id"]
    change = invoke("change", "begin", "US-010", "--session", session)["change_id"]
    for path, original in dirty.items():
        path.write_bytes(original + b"contract=ready\n")
    candidate = workspace / "outputs/price.json"
    valid = candidate.read_bytes()
    candidate.write_text('{"price":125}')
    comparison = invoke("behavior", "compare", "--profile", "demo", expected=1)
    failed = invoke("change", "verify", change, expected=1)
    assert failed["outcome"] == "FAILED"
    assert [gate["exit_code"] for gate in failed["gates"]] == [0, 0, 0, 1]
    assert failed["gates"][-1]["id"] == "behavior-compare"
    assert failed["gates"][-1]["required"]
    evidence = invoke("change", "evidence", failed["run_id"])
    assert evidence["current_applicability"]["status"] == "matches"
    diff = invoke("behavior", "diff", "--run", failed["run_id"])
    report = diff["behavior_reports"][0]
    assert report["checks"] == comparison["checks"]
    assert report["checks"][0]["differences"][0]["path"] == "/price"
    invoke(
        "change",
        "finish",
        change,
        "--run",
        failed["run_id"],
        expected=1,
        error="not a verified task run",
    )
    candidate.write_bytes(valid)
    repaired = invoke("behavior", "compare", "--profile", "demo")
    passed = invoke("change", "verify", change)
    assert passed["outcome"] == "VERIFIED"
    assert [gate["exit_code"] for gate in passed["gates"]] == [0, 0, 0, 0]
    for run in (failed, passed):
        assert run["session_id"] == session and run["attempt_id"] == change
    run_id = passed["run_id"]
    candidate.write_text('{"price":150}')
    invoke(
        "change",
        "finish",
        change,
        "--run",
        run_id,
        expected=1,
        error="no longer matches",
    )
    stale = invoke("change", "evidence", run_id)
    assert stale["outcome"] == "VERIFIED"
    assert stale["current_applicability"]["status"] == "different"
    candidate.write_bytes(valid)
    finished = invoke("change", "finish", change, "--run", run_id)
    assert finished["current_applicability"]["status"] == "matches"
    receipt = finished["receipt"]
    for key in (
        "session_id",
        "attempt_id",
        "run_id",
        "checkpoint_id",
        "policy_digest",
    ):
        assert receipt[key] == passed[key]
    candidate.write_text('{"price":175}')
    historical = invoke("change", "finish", change, "--run", run_id)
    assert historical["historical"] and historical["receipt"] == receipt
    assert historical["current_applicability"]["status"] == "different"
    assert (
        invoke("behavior", "diff", "--run", run_id)["current_applicability"]["status"]
        == "different"
    )
    candidate.write_bytes(valid)
    assert all(path.read_bytes() == original for path, original in preserved.items())
    assert all(
        path.read_bytes() == original + b"contract=ready\n"
        for path, original in dirty.items()
    )
    assert (
        subprocess.check_output(
            ["git", "status", "--porcelain"], cwd=workspace / "schemas"
        )
        == b""
    )
    return {session, change, failed["run_id"], run_id, receipt["id"]}, (
        comparison,
        repaired,
    )


def test_failure_repair_and_stale_refusal(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", f"{Path(sys.executable).parent}:{os.environ['PATH']}")
    shell_ids, shell_results = exercise(tmp_path / "shell", "shell")
    agent_ids, agent_results = exercise(tmp_path / "agent", "agent")
    assert shell_ids.isdisjoint(agent_ids)
    assert shell_results == agent_results
