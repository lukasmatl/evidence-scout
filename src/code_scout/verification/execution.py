"""Bounded, sequential execution of a frozen verification profile."""

from __future__ import annotations

import contextvars
import hashlib
import json
import os
import signal
import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from code_scout.verification.behavior.evidence import retain_report
from code_scout.verification.checkpoints import _expand_patterns
from code_scout.verification.contracts import (
    GateOutcome,
    GateResult,
    GateScope,
    WorkspaceCheckpoint,
    WorkspaceMember,
)
from code_scout.verification.integrity import IntegrityCheck
from code_scout.verification.policy import GateDefinition, VerificationProfile
from code_scout.verification.store import RunArtifactWriter

_CLEANUP_SECONDS = 5.0
_POLL_SECONDS = 0.02


@dataclass(frozen=True)
class ProfileExecution:
    """Observations from exactly one complete profile execution."""

    candidate_digest: str
    gates: tuple[GateResult, ...]
    integrity_checks: tuple[IntegrityCheck, ...] = ()

    @property
    def integrity_drifted(self) -> bool:
        return any(check.drifted for check in self.integrity_checks)


class _Output:
    def __init__(self, limit: int) -> None:
        self.limit = limit
        self.chunks: list[bytes] = []
        self.size = 0
        self.retained = 0
        self.complete = False

    def add(self, chunk: bytes) -> None:
        self.size += len(chunk)
        remaining = self.limit - self.retained
        if remaining > 0:
            kept = chunk[:remaining]
            self.chunks.append(kept)
            self.retained += len(kept)


def execute_frozen_profile(
    *,
    profile: VerificationProfile,
    members: tuple[WorkspaceMember, ...],
    workspace_root: Path,
    candidate: WorkspaceCheckpoint,
    artifact_writer: RunArtifactWriter | None = None,
    policy_digest: str = "",
    cancel_event: threading.Event | None = None,
    integrity_check: Callable[[], IntegrityCheck] | None = None,
) -> ProfileExecution:
    """Run every declared gate once, against one already-captured candidate.

    The caller supplies the retained candidate rather than an attempt or prior
    receipt.  Consequently every result is bound to the same aggregate digest
    and cannot be assembled from earlier repository-only runs.
    """

    roots = {member.id: Path(member.root).resolve() for member in members}
    if set(roots) != set(profile.repositories):
        raise ValueError("profile members do not match the frozen session")
    workspace = workspace_root.resolve()
    results: list[GateResult] = []
    integrity_checks: list[IntegrityCheck] = []
    stopped = False
    for gate in profile.gates:
        if integrity_check is not None:
            observed = integrity_check()
            integrity_checks.append(observed)
            if observed.drifted:
                stopped = True
        if stopped or (cancel_event is not None and cancel_event.is_set()):
            results.append(_not_run(gate, candidate.workspace_digest))
            stopped = True
            continue
        pause = getattr(activity_listener.get(), "pause", None)
        if pause and not pause.before_launch():
            results.append(_not_run(gate, candidate.workspace_digest))
            stopped = True
            continue
        result = _execute_gate(
            gate=gate,
            roots=roots,
            workspace=workspace,
            candidate_digest=candidate.workspace_digest,
            policy_digest=policy_digest,
            profile=profile,
            artifact_writer=artifact_writer,
            cancel_event=cancel_event,
        )
        results.append(result)
        if integrity_check is not None:
            observed = integrity_check()
            integrity_checks.append(observed)
            if observed.drifted:
                stopped = True
        if result.outcome is GateOutcome.CANCELLED:
            stopped = True
    # A final capture is deliberately separate from the after-gate checks: it
    # closes the small interval between the final receipt and publication.
    if integrity_check is not None:
        integrity_checks.append(integrity_check())
    return ProfileExecution(
        candidate.workspace_digest, tuple(results), tuple(integrity_checks)
    )


def _execute_gate(
    *,
    gate: GateDefinition,
    roots: dict[str, Path],
    workspace: Path,
    candidate_digest: str,
    policy_digest: str,
    profile: VerificationProfile,
    artifact_writer: RunArtifactWriter | None,
    cancel_event: threading.Event | None,
) -> GateResult:
    cwd = _cwd(gate, roots, workspace)
    started_at = _now()
    started = time.monotonic()
    env = _environment(profile.environment_allowlist)
    secrets = (
        tuple(
            env[name]
            for name in profile.environment_allowlist
            if name in env
            and env[name]
            and name not in {"PATH", "HOME", "TMPDIR", "LANG", "LC_ALL", "SYSTEMROOT"}
        )
        if gate.behavior_report
        else ()
    )
    secrets = tuple(set(secrets) | {json.dumps(secret)[1:-1] for secret in secrets})
    complete_stream = False
    executable = _find_executable(gate.argv[0], env)
    before = _binary_digest(Path(executable)) if executable else None
    stdout = _Output(profile.limits.stdout_bytes)
    stderr = _Output(profile.limits.stderr_bytes)
    outcome = GateOutcome.ERROR
    exit_code: int | None = None
    if executable is not None:
        try:
            process = subprocess.Popen(
                gate.argv,
                cwd=cwd,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                shell=False,
                start_new_session=True,
            )
            listener = activity_listener.get()
            if listener:
                listener.gate(gate)
            stdout_thread = _drain(process.stdout, stdout, "stdout", secrets)
            stderr_thread = _drain(process.stderr, stderr, "stderr", secrets)
            outcome, exit_code = _wait(process, gate.timeout_seconds, cancel_event)
            stdout_thread.join(timeout=_CLEANUP_SECONDS)
            stderr_thread.join(timeout=_CLEANUP_SECONDS)
            complete_stream = stdout.complete
        except OSError as error:
            stderr.add(str(error).encode("utf-8", "replace"))
            outcome = GateOutcome.ERROR
        finally:
            if activity_listener.get():
                activity_listener.get().gate(None)
    after = _binary_digest(Path(executable)) if executable else None
    stdout_record, stderr_record, persistence_error = _persist_logs(
        artifact_writer, gate.id, stdout, stderr, profile, secrets
    )
    behavior_record = None
    if gate.behavior_report and persistence_error is None:
        try:
            if (
                artifact_writer is None
                or not complete_stream
                or stdout.size != stdout.retained
            ):
                raise ValueError("missing or truncated behavior evidence")
            protected_paths = _expand_patterns(
                workspace, profile.workspace_protected_paths
            )
            for member_id, root in roots.items():
                protected_paths.update(
                    (root.relative_to(workspace) / path).as_posix()
                    for path in _expand_patterns(
                        root, profile.repositories[member_id].protected_paths
                    )
                )
            behavior_record = retain_report(
                artifact_writer,
                workspace=workspace,
                profile=profile.id,
                protected_paths=protected_paths,
                member_roots=roots,
                gate_id=gate.id,
                policy_digest=policy_digest,
                stdout=b"".join(stdout.chunks),
                exit_code=exit_code,
                secrets=secrets,
            )
        except Exception:
            persistence_error = "mandatory behavior report unavailable or invalid"
    finished = time.monotonic()
    return GateResult(
        id=gate.id,
        scope=gate.scope,
        repository_ids=gate.repository_ids,
        candidate_digest=candidate_digest,
        required=gate.required,
        argv=gate.argv,
        cwd=str(cwd),
        timeout_seconds=gate.timeout_seconds,
        outcome=outcome,
        exit_code=exit_code,
        evidence_complete=persistence_error is None,
        persistence_error=persistence_error,
        executable_path=executable,
        executable_sha256_before=before,
        executable_sha256_after=after,
        started_at=started_at,
        finished_at=_now(),
        duration_seconds=finished - started,
        stdout=stdout_record,
        stderr=stderr_record,
        behavior_report=behavior_record,
    )


def _cwd(gate: GateDefinition, roots: dict[str, Path], workspace: Path) -> Path:
    root = (
        workspace
        if gate.scope is GateScope.WORKSPACE
        else roots[gate.repository_ids[0]]
    )
    cwd = (root / gate.cwd).resolve()
    try:
        cwd.relative_to(root)
    except ValueError as error:
        raise ValueError(f"gate cwd escapes declared root: {gate.id}") from error
    if not cwd.is_dir():
        raise ValueError(f"gate cwd is not a directory: {gate.id}")
    return cwd


def _environment(allowlist: tuple[str, ...]) -> dict[str, str]:
    required = ("PATH", "HOME", "TMPDIR", "LANG", "LC_ALL", "SYSTEMROOT")
    names = set(required) | set(allowlist)
    return {name: os.environ[name] for name in names if name in os.environ}


def _find_executable(command: str, env: dict[str, str]) -> str | None:
    candidate = Path(command)
    if candidate.parent != Path("."):
        return str(candidate.resolve()) if os.access(candidate, os.X_OK) else None
    for directory in os.get_exec_path(env):
        path = Path(directory) / command
        if path.is_file() and os.access(path, os.X_OK):
            return str(path.resolve())
    return None


activity_listener = contextvars.ContextVar("activity", default=None)


def _drain(
    stream: object, output: _Output, name="stdout", secrets=()
) -> threading.Thread:
    listener = activity_listener.get()
    emit = listener.stream(name, secrets) if listener else None

    def read() -> None:
        assert hasattr(stream, "read")
        while chunk := getattr(stream, "read1", stream.read)(65536):
            if emit:
                emit(chunk)
            output.add(chunk)
        output.complete = True

    thread = threading.Thread(target=read, daemon=True)
    thread.start()
    return thread


def _wait(
    process: subprocess.Popen[bytes], timeout: int, cancel: threading.Event | None
) -> tuple[GateOutcome, int | None]:
    deadline = time.monotonic() + timeout
    pause = getattr(activity_listener.get(), "pause", None)
    try:
        while process.poll() is None:
            if (cancel is not None and cancel.is_set()) or (
                pause and pause.poll(process) == "cancelled"
            ):
                _stop_process_group(process)
                return GateOutcome.CANCELLED, process.returncode
            if time.monotonic() >= deadline:
                _stop_process_group(process)
                return GateOutcome.TIMEOUT, process.returncode
            time.sleep(_POLL_SECONDS)
    except BaseException:
        _stop_process_group(process)
        raise
    finally:
        if pause:
            pause.release()
    return (
        GateOutcome.PASS if process.returncode == 0 else GateOutcome.FAIL,
        process.returncode,
    )


def _stop_process_group(process: subprocess.Popen[bytes]) -> None:
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        process.wait(timeout=_CLEANUP_SECONDS)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait(timeout=_CLEANUP_SECONDS)


def _persist_logs(
    writer: RunArtifactWriter | None,
    gate_id: str,
    stdout: _Output,
    stderr: _Output,
    profile: VerificationProfile,
    secrets: tuple[str, ...] = (),
) -> tuple[dict[str, object] | None, dict[str, object] | None, str | None]:
    if writer is None:
        return _record(stdout), _record(stderr), None
    try:
        out = writer.write_stream(
            f"gates/{gate_id}.stdout.log",
            stdout.chunks,
            stream_limit=profile.limits.stdout_bytes,
            secrets=secrets,
        )
        err = writer.write_stream(
            f"gates/{gate_id}.stderr.log",
            stderr.chunks,
            stream_limit=profile.limits.stderr_bytes,
            secrets=secrets,
        )
        out["original_size_bytes"] = stdout.size
        out["truncated"] = out["truncated"] or stdout.size > profile.limits.stdout_bytes
        err["original_size_bytes"] = stderr.size
        err["truncated"] = err["truncated"] or stderr.size > profile.limits.stderr_bytes
        return out, err, None
    except Exception as error:
        return None, None, str(error)


def _record(output: _Output) -> dict[str, object]:
    return {
        "original_size_bytes": output.size,
        "retained_size_bytes": output.retained,
        "truncated": output.size > output.limit,
    }


def _binary_digest(path: Path) -> str | None:
    try:
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            while chunk := stream.read(65536):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


def _not_run(gate: GateDefinition, candidate_digest: str) -> GateResult:
    return GateResult(
        id=gate.id,
        scope=gate.scope,
        repository_ids=gate.repository_ids,
        candidate_digest=candidate_digest,
        required=gate.required,
        argv=gate.argv,
        timeout_seconds=gate.timeout_seconds,
        outcome=GateOutcome.NOT_RUN,
    )


def _now() -> str:
    return datetime.now(UTC).isoformat()
