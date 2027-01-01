"""Private evaluation publication. Only UUID directories under runs are final."""

import fcntl
import hashlib
import json
import os
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID, uuid4

from scout_core.storage import storage_path

from ..equip.evaluation_policy import POLICY_VERSION, aggregate, decide_target
from .models import Execution, Probe, RunSummary, TargetResult
from .normalize import Coverage, decode, normalize_findings
from .skillevaluator import FLAGS, VERSION, RunResult, read_report, validate
from .snapshot import verify


@dataclass(frozen=True)
class Attempt:
    result: TargetResult
    location: str
    content_digest: str | None
    report: bytes | None = None
    cache_source: dict[str, str] | None = None
    cache_key: str | None = None


def run_path(workspace: Path, run_id: str) -> Path:
    if str(UUID(run_id)) != run_id or UUID(run_id).version != 4:
        raise ValueError("Invalid run ID")
    return storage_path("factory", "evaluations", "runs", run_id, workspace=workspace)


def _write(path: Path, data: bytes) -> None:
    with path.open("xb") as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(data)


def publish_run(
    workspace: Path,
    attempts: list[Attempt],
    *,
    started: datetime,
    configuration_digest: str,
    policy_version: str,
) -> Path:
    if started.utcoffset() is None or workspace.is_symlink():
        raise ValueError("Expected aware start time and real workspace")
    root = workspace.resolve(strict=True)
    runs = storage_path("factory", "evaluations", "runs", workspace=root, create=True)
    if runs != root / ".evidence-scout/factory/evaluations/runs":
        raise ValueError("Unexpected evaluation store")
    run_id = str(uuid4())
    destination = run_path(root, run_id)
    records = []
    findings = {}
    summary = RunSummary(run_id, tuple(a.result for a in attempts)).to_dict()
    summary["decision"] = aggregate(a.result for a in attempts)
    with TemporaryDirectory(dir=runs.parent, prefix=".stage-") as directory:
        stage = Path(directory)
        for attempt, public in zip(attempts, summary["targets"], strict=True):
            result = attempt.result
            target_id = str(uuid4())
            public["targetId"] = target_id
            if result.execution.state == "cancelled":
                public.update(decision="incomplete", installationAllowed=False)
            findings[target_id] = public.pop("findings")
            digest = None
            if attempt.report is not None:
                raw = stage / "raw" / target_id
                raw.parent.mkdir(mode=0o700, exist_ok=True)
                raw.mkdir(mode=0o700)
                _write(raw / "report.json", attempt.report)
                digest = hashlib.sha256(attempt.report).hexdigest()
            records.append(
                {
                    "targetId": target_id,
                    "origin": result.identity.origin,
                    "skillId": result.identity.logical_id,
                    "location": attempt.location,
                    "contentDigest": attempt.content_digest,
                    "tool": public["evaluator"],
                    "scannerVersion": result.evaluator.scanner_version,
                    "checks": {
                        check.name: check.completed
                        for check in result.required_checks or ()
                    },
                    "durationMs": result.execution.duration_ms,
                    "exitState": result.execution.state,
                    "exitCode": result.execution.exit_code,
                    "rawDigest": digest,
                    "cacheSource": attempt.cache_source,
                    "cacheKey": attempt.cache_key,
                    "scope": result.identity.scope,
                }
            )
        manifest = {
            "schemaVersion": 1,
            "runId": run_id,
            "startedAt": started.astimezone(UTC).isoformat(),
            "finishedAt": datetime.now(UTC).isoformat(),
            "configurationDigest": configuration_digest,
            "policyVersion": policy_version,
            "targets": records,
        }
        for name, value in (
            ("summary", summary),
            ("findings", {"schemaVersion": 1, "targets": findings}),
            ("manifest", manifest),
        ):
            _write(stage / f"{name}.json", json.dumps(value, allow_nan=False).encode())
        stage.rename(destination)
    _history(runs)
    return destination


def _manifest(path: Path) -> datetime:
    try:
        file = path / "manifest.json"
        if path.is_symlink() or file.is_symlink():
            raise ValueError
        data = json.loads(file.read_bytes())
        finished = datetime.fromisoformat(data["finishedAt"])
        if (
            data["schemaVersion"] != 1
            or data["runId"] != path.name
            or finished.tzinfo != UTC
            or datetime.fromisoformat(data["startedAt"]).tzinfo != UTC
            or not isinstance(data["targets"], list)
            or not all(
                isinstance(t, dict) and isinstance(t.get("exitState"), str)
                for t in data["targets"]
            )
        ):
            raise ValueError
        return finished
    except (OSError, ValueError, TypeError, KeyError) as error:
        raise ValueError(f"Corrupt evaluation manifest for {path.name}") from error


def _history(runs: Path) -> list[str]:
    store = runs.parent
    descriptor = os.open(store, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        entries = []
        for path in runs.iterdir():
            try:
                identifier = UUID(path.name)
            except ValueError:
                continue
            if (
                identifier.version == 4
                and str(identifier) == path.name
                and path.is_dir()
            ):
                entries.append((_manifest(path), path.name))
        ids = [name for _, name in sorted(entries, reverse=True)]
        index = store / "index.json"
        payload = json.dumps({"schemaVersion": 1, "runs": ids}).encode()
        if index.is_symlink() or not index.is_file() or index.read_bytes() != payload:
            with TemporaryDirectory(dir=store) as directory:
                pending = Path(directory) / "index.json"
                _write(pending, payload)
                pending.replace(index)
        return ids
    finally:
        os.close(descriptor)


def read_run(workspace: Path, run_id: str | None = None) -> Path:
    """Return a finalized run directory, newest first when no ID is supplied."""
    root = workspace.resolve()
    runs = root / ".evidence-scout/factory/evaluations/runs"
    if workspace.is_symlink() or runs.resolve() != runs:
        raise ValueError("Unexpected evaluation store")
    if run_id is not None:
        path = run_path(root, run_id)
        if path.parent != runs or not path.is_dir():
            raise FileNotFoundError("Missing evaluation run")
        _manifest(path)
        return path
    ids = _history(runs) if runs.is_dir() else []
    if not ids:
        raise FileNotFoundError("No evaluation history")
    return runs / ids[0]


def cache_key(snapshot, tool, configuration_digest, policy_version, tier=1):
    identity = snapshot.identity
    versions = sorted((name, version) for name, _, version in tool.scanners)
    inputs = [
        snapshot.content_digest,
        identity.scope,
        identity.origin,
        identity.logical_id,
        tool.version,
        tool.rules_digest,
        tool.settings_digest,
        configuration_digest,
        policy_version,
        *[version for _, version in versions],
    ]
    if (
        tier != 1
        or tool.settings != FLAGS
        or tool.version != VERSION
        or sorted(name for name, _ in versions) != ["gitleaks", "skillspector"]
        or any(
            not isinstance(value, str)
            or not value.strip()
            or value.strip().lower() == "unknown"
            for value in inputs
        )
    ):
        return None
    payload = ["factory-cache-v1", 1, tier, inputs, versions, tool.settings]
    return hashlib.sha256(json.dumps(payload).encode()).hexdigest()


def _lookup(workspace, key, tool):
    runs = run_path(workspace, str(uuid4())).parent
    if not runs.is_dir():
        return None
    for identifier in _history(runs):
        path = runs / identifier
        for record in json.loads((path / "manifest.json").read_bytes())["targets"]:
            if record.get("cacheKey") != key or record.get("cacheSource") is not None:
                continue
            try:
                target = record["targetId"]
                if str(UUID(target)) != target or (path / "raw").is_symlink():
                    return None
                directory = path / "raw" / target
                if record["exitState"] != "complete" or directory.is_symlink():
                    return None
                report = read_report(directory / "report.json")
                if report is None or report.sha256 != record["rawDigest"]:
                    return None
                run = RunResult("completed", record["exitCode"], report=report)
                if decode(tool, run).failure_kind:
                    return None
                return run, {
                    "runId": identifier,
                    "targetId": target,
                    "rawDigest": report.sha256,
                }
            except (OSError, KeyError, TypeError, ValueError, AttributeError):
                return None
    return None


def evaluate_run(
    workspace,
    staged_targets,
    tool,
    *,
    configuration_digest,
    policy_version=str(POLICY_VERSION),
    refresh=False,
    evaluated_install=False,
    cancel=None,
    timeout=180,
    probe_failure=None,
):
    started = datetime.now(UTC)
    attempts = []
    if tool is None:
        evaluator = Probe("skillevaluator", failure=probe_failure)
        for staged in staged_targets:
            snapshot = staged.snapshot
            result = decide_target(
                snapshot.identity,
                evaluator,
                Execution("failed", probe_failure, None),
                Coverage(None, (), (), probe_failure, False),
            )
            attempts.append(Attempt(result, staged.skill.name, snapshot.content_digest))
        return publish_run(
            workspace,
            attempts,
            started=started,
            configuration_digest=configuration_digest,
            policy_version=policy_version,
        )
    versions = json.dumps(sorted((name, version) for name, _, version in tool.scanners))
    probe = Probe("skillevaluator", tool.version, versions)
    for staged in staged_targets:
        snapshot = staged.snapshot
        key = cache_key(snapshot, tool, configuration_digest, policy_version)
        hit = None
        if key and not refresh and not evaluated_install:
            hit = _lookup(workspace, key, tool)
        source = None
        if cancel and cancel.is_set():
            run = RunResult("cancelled", None)
        elif hit:
            run, source = hit
        else:
            options = {}
            if cancel is not None:
                options["cancel"] = cancel
            if timeout != 180:
                options["timeout"] = timeout
            try:
                run = validate(tool, staged, **options)
            except (OSError, ValueError):
                run = RunResult("launch_failed", None)
        coverage = decode(tool, run)
        try:
            intact = verify(staged)
        except (OSError, ValueError):
            intact = False
        if not intact and run.outcome != "cancelled":
            coverage = replace(coverage, failure_kind="snapshot_changed")
        report = run.report
        execution = Execution(
            "cancelled"
            if run.outcome == "cancelled"
            else "failed"
            if coverage.failure_kind
            else "complete",
            coverage.failure_kind,
            run.returncode,
            report_digest=report.sha256 if report else None,
        )
        findings = (
            normalize_findings(snapshot.identity, report.data["results"])
            if report
            else ()
        )
        result = decide_target(snapshot.identity, probe, execution, coverage, findings)
        attempts.append(
            Attempt(
                result,
                staged.skill.name,
                snapshot.content_digest,
                report.original if report else None,
                source,
                key if not coverage.failure_kind else None,
            )
        )
    return publish_run(
        workspace,
        attempts,
        started=started,
        configuration_digest=configuration_digest,
        policy_version=policy_version,
    )
