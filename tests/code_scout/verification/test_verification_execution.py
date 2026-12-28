from __future__ import annotations

import hashlib
import json
import shlex
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from code_scout.verification import (
    CapturedMember,
    GateDefinition,
    GateOutcome,
    GateScope,
    MemberRole,
    ResultInputs,
    VerificationLimits,
    VerificationProfile,
    WorkspaceCheckpoint,
    WorkspaceMember,
    begin_session,
    check_session_integrity,
    execute_frozen_profile,
    reduce_result,
)
from code_scout.verification.attempts import _load_session


def _candidate() -> WorkspaceCheckpoint:
    return WorkspaceCheckpoint(
        id="checkpoint-candidate",
        workspace_digest="whole-workspace-candidate",
        members=(
            CapturedMember("api", MemberRole.EDITABLE, "api-git", (), (), "api"),
            CapturedMember("web", MemberRole.EDITABLE, "web-git", (), (), "web"),
        ),
    )


def _profile(*gates: GateDefinition, limit: int = 1024) -> VerificationProfile:
    return VerificationProfile(
        id="frozen",
        repositories={"api": object(), "web": object()},
        gates=gates,
        environment_allowlist=("PATH",),
        limits=VerificationLimits(stdout_bytes=limit, stderr_bytes=limit),
    )


def _members(tmp_path: Path) -> tuple[WorkspaceMember, ...]:
    return tuple(
        WorkspaceMember(id=name, root=str(tmp_path / name), role=MemberRole.EDITABLE)
        for name in ("api", "web")
    )


def _run(tmp_path: Path, profile: VerificationProfile, **kwargs: object):
    for name in ("api", "web"):
        (tmp_path / name).mkdir(exist_ok=True)
    return execute_frozen_profile(
        profile=profile,
        members=_members(tmp_path),
        workspace_root=tmp_path,
        candidate=_candidate(),
        **kwargs,
    )


def test_workspace_failure_cannot_be_hidden_by_passing_repository_gates(
    tmp_path: Path,
) -> None:
    execution = _run(
        tmp_path,
        _profile(
            GateDefinition(
                "api", GateScope.REPOSITORY, ("api",), ("sh", "-c", "exit 0")
            ),
            GateDefinition(
                "web", GateScope.REPOSITORY, ("web",), ("sh", "-c", "exit 0")
            ),
            GateDefinition(
                "integration",
                GateScope.WORKSPACE,
                ("api", "web"),
                ("sh", "-c", "exit 1"),
            ),
        ),
    )

    assert [gate.outcome for gate in execution.gates] == [
        GateOutcome.PASS,
        GateOutcome.PASS,
        GateOutcome.FAIL,
    ]
    assert all(
        gate.candidate_digest == "whole-workspace-candidate" for gate in execution.gates
    )
    assert reduce_result(ResultInputs(gates=execution.gates)).outcome.value == "FAILED"


def test_optional_failure_and_misleading_stdout_do_not_change_process_verdict(
    tmp_path: Path,
) -> None:
    execution = _run(
        tmp_path,
        _profile(
            GateDefinition(
                "required",
                GateScope.REPOSITORY,
                ("api",),
                ("sh", "-c", "echo VERIFIED; exit 1"),
            ),
            GateDefinition(
                "optional",
                GateScope.WORKSPACE,
                ("api", "web"),
                ("sh", "-c", "exit 1"),
                required=False,
            ),
        ),
    )

    assert [gate.outcome for gate in execution.gates] == [
        GateOutcome.FAIL,
        GateOutcome.FAIL,
    ]
    assert execution.gates[0].exit_code == 1


def test_timeout_kills_child_process_group_and_flooded_output_is_bounded(
    tmp_path: Path,
) -> None:
    started = time.monotonic()
    execution = _run(
        tmp_path,
        _profile(
            GateDefinition(
                "child",
                GateScope.REPOSITORY,
                ("api",),
                ("sh", "-c", "sleep 30 & wait"),
                timeout_seconds=1,
            ),
            GateDefinition(
                "flood",
                GateScope.WORKSPACE,
                ("api", "web"),
                ("sh", "-c", "yes x | head -c 10000"),
            ),
            limit=128,
        ),
    )

    assert execution.gates[0].outcome is GateOutcome.TIMEOUT
    assert time.monotonic() - started < 5
    assert execution.gates[1].outcome is GateOutcome.PASS
    assert execution.gates[1].stdout == {
        "original_size_bytes": 10000,
        "retained_size_bytes": 128,
        "truncated": True,
    }


def test_cancellation_marks_current_and_remaining_gates_not_run(tmp_path: Path) -> None:
    cancel = threading.Event()
    timer = threading.Timer(0.1, cancel.set)
    timer.start()
    try:
        execution = _run(
            tmp_path,
            _profile(
                GateDefinition(
                    "blocked", GateScope.REPOSITORY, ("api",), ("sh", "-c", "sleep 30")
                ),
                GateDefinition(
                    "later", GateScope.WORKSPACE, ("api", "web"), ("sh", "-c", "exit 0")
                ),
            ),
            cancel_event=cancel,
        )
    finally:
        timer.cancel()

    assert [gate.outcome for gate in execution.gates] == [
        GateOutcome.CANCELLED,
        GateOutcome.NOT_RUN,
    ]


def test_missing_executable_is_error_and_later_gate_still_runs(tmp_path: Path) -> None:
    execution = _run(
        tmp_path,
        _profile(
            GateDefinition(
                "missing", GateScope.REPOSITORY, ("api",), ("does-not-exist-123",)
            ),
            GateDefinition(
                "later", GateScope.WORKSPACE, ("api", "web"), ("sh", "-c", "exit 0")
            ),
        ),
    )

    assert [gate.outcome for gate in execution.gates] == [
        GateOutcome.ERROR,
        GateOutcome.PASS,
    ]


def test_gate_editing_another_member_invalidates_the_aggregate_candidate(
    tmp_path: Path,
) -> None:
    for name in ("api", "web"):
        (tmp_path / name).mkdir()
        subprocess.run(["git", "init", "-q"], cwd=tmp_path / name, check=True)
    (tmp_path / "api" / "source.txt").write_text("before")
    (tmp_path / "web" / "source.txt").write_text("before")
    policy_path = tmp_path / "policy.toml"
    policy_path.write_text(
        """schema_version = 1
[profiles.default.repositories.api]
[profiles.default.repositories.web]
[[profiles.default.steps]]
id = "mutator"
scope = "repository"
repository = "api"
argv = ["sh", "-c", "printf changed > ../web/source.txt"]
"""
    )
    session = begin_session(
        workspace_root=tmp_path,
        repositories=(
            ("api", "api", MemberRole.EDITABLE),
            ("web", "web", MemberRole.EDITABLE),
        ),
        policy_path=policy_path,
        profile_id="default",
    )
    _, candidate, profile = _load_session(tmp_path, session.id)
    execution = execute_frozen_profile(
        profile=profile,
        members=(
            WorkspaceMember(id="api", root=str(tmp_path / "api")),
            WorkspaceMember(id="web", root=str(tmp_path / "web")),
        ),
        workspace_root=tmp_path,
        candidate=candidate,
        integrity_check=lambda: check_session_integrity(
            workspace_root=tmp_path, session_id=session.id, candidate=candidate
        ),
    )

    assert execution.gates[0].outcome is GateOutcome.PASS
    assert execution.integrity_drifted
    assert execution.integrity_checks[-1].candidate_drift


@pytest.mark.parametrize(
    ("passed", "child_exit", "verify_exit", "finish_exit"),
    [
        pytest.param(True, 0, 0, 0, id="ordinary-success"),
        pytest.param(False, 0, 0, 0, id="structured-failure-zero-exit"),
        pytest.param(False, 1, 1, 1, id="required-nonzero"),
    ],
)
def test_native_workspace_gate_boundary(
    tmp_path: Path, passed: bool, child_exit: int, verify_exit: int, finish_exit: int
) -> None:
    fixture = Path(__file__).parents[1] / "fixtures/change-verification"
    workspace = tmp_path / "workspace"
    subprocess.run(["sh", str(fixture / "bootstrap.sh"), str(workspace)], check=True)

    # Extend only the disposable policy before admission. The result is a
    # generated workspace-root output, outside the declared integration inputs.
    policy = workspace / "verification.toml"
    policy.write_text(
        policy.read_text().replace(
            '["integration/check_contracts.py"]',
            '["integration/check_contracts.py", "integration/structured_check.py"]',
        )
        + """
[[profiles.demo.steps]]
id = "structured-check"
scope = "workspace"
repositories = ["api", "client", "schemas"]
argv = ["python3", "integration/structured_check.py"]
"""
    )
    verdict = {"status": "completed", "passed": passed}
    (workspace / "integration/structured_check.py").write_text(
        "import json\nimport sys\nfrom pathlib import Path\n"
        f"result = {verdict!r}\n"
        'Path("result.json").write_text(json.dumps(result))\n'
        "print(json.dumps(result))\n"
        'print("structured check completed", file=sys.stderr)\n'
        f"sys.exit({child_exit})\n"
    )

    def cli(*args: str, expected_exit: int = 0) -> dict:
        argv = [
            str(Path(sys.executable).with_name("code-scout")),
            "change",
            *args,
            "--workspace",
            str(workspace),
            "--format",
            "json",
        ]
        result = subprocess.run(argv, capture_output=True, text=True)
        print(f"{shlex.join(argv)} -> {result.returncode}")
        assert result.returncode == expected_exit, (result.stdout, result.stderr)
        return (
            json.loads(result.stdout)
            if result.returncode == 0 or args[0] == "verify"
            else {}
        )

    session = cli(
        "session",
        "begin",
        "--repo",
        "api=api",
        "--repo",
        "client=client",
        "--reference-repo",
        "schemas=schemas",
        "--policy",
        policy.name,
        "--profile",
        "demo",
    )["session_id"]
    change = cli("begin", "US-001", "--session", session)["change_id"]
    for member in ("api", "client"):
        state = workspace / member / "src/state.txt"
        state.write_text(state.read_text() + "contract=ready\n")

    run = cli("verify", change, expected_exit=verify_exit)
    assert run["outcome"] == ("VERIFIED" if child_exit == 0 else "FAILED")
    assert run["session_id"] == session
    assert run["attempt_id"] == change
    assert run["checkpoint_id"]
    assert run["policy_digest"]
    assert run["scope"] == "task"
    assert [gate["exit_code"] for gate in run["gates"]] == [0, 0, 0, child_exit]
    assert all(
        gate["candidate_digest"] == run["candidate_digest"] for gate in run["gates"]
    )
    gate = run["gates"][-1]
    assert gate["id"] == "structured-check"
    assert gate["scope"] == "workspace"
    assert gate["repository_ids"] == ["api", "client", "schemas"]
    assert gate["argv"] == ["python3", "integration/structured_check.py"]
    assert gate["cwd"] == str(workspace.resolve())
    assert gate["required"] is True
    assert gate["outcome"] == ("PASS" if child_exit == 0 else "FAIL")
    assert gate["evidence_complete"] is True
    assert json.loads((workspace / "result.json").read_text()) == verdict

    retained = (
        workspace / ".evidence-scout/code-scout/verification/runs" / run["run_id"]
    )
    for stream, expected in (
        ("stdout", (json.dumps(verdict) + "\n").encode()),
        ("stderr", b"structured check completed\n"),
    ):
        log = gate[stream]
        assert (retained / log["name"]).read_bytes() == expected
        assert log["sha256"] == hashlib.sha256(expected).hexdigest()
        assert log["size_bytes"] == log["original_size_bytes"] == len(expected)
        assert log["truncated"] is False
    evidence = cli("evidence", run["run_id"])
    assert evidence["gates"] == run["gates"]
    assert evidence["current_applicability"]["status"] == "matches"
    print(
        json.dumps(
            {
                key: run[key]
                for key in (
                    "session_id",
                    "attempt_id",
                    "run_id",
                    "checkpoint_id",
                    "candidate_digest",
                    "policy_digest",
                    "scope",
                    "outcome",
                )
            }
            | {"gate": gate, "result": verdict},
            sort_keys=True,
        )
    )
    cli("finish", change, "--run", run["run_id"], expected_exit=finish_exit)
