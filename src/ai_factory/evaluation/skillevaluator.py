"""Offline preflight for the pinned Tier 1 adapter."""

import hashlib
import json
import math
import os
import re
import selectors
import signal
import stat
import subprocess
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event

from .snapshot import Staged

VERSION = "1.5.0"
FLAGS = ("--tiers", "1", "--no-llm", "--report", "json")


class ProbeError(ValueError):
    pass


@dataclass(frozen=True)
class Inventory:
    executable: Path
    search: str
    scanners: tuple[tuple[str, Path, str], ...]
    version: str = VERSION
    settings: tuple[str, ...] = FLAGS
    rules_digest: str | None = None
    settings_digest: str | None = None

    @property
    def cacheable(self):
        return bool(self.rules_digest and self.settings_digest)

    def scan_command(self, staged: Staged):
        return [
            str(self.executable),
            "validate",
            str(staged.skill),
            *self.settings,
            "--output-dir",
            str(staged.output),
        ]


LOG_LIMIT = 16384


REPORT_LIMIT = 8 * 1024 * 1024
REPORT_NAME = re.compile(r"skillevaluator-output-[0-9]{20}-[a-f0-9]{12}\.json")


@dataclass(frozen=True)
class RawReport:
    original: bytes
    sha256: str
    data: dict


def _unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate key")
    return result


def _finite(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("nonfinite number")
    return number


def _compatible(data):
    return (
        isinstance(data, dict)
        and data.get("version") == VERSION
        and isinstance(data.get("overall_status"), str)
        and type(data.get("overall_passed")) is bool
        and isinstance(data.get("incomplete_scans"), list)
        and isinstance(data.get("results"), list)
        and bool(data["results"])
        and all(
            isinstance(row, dict)
            and isinstance(row.get("validator"), str)
            and isinstance(row.get("status"), str)
            and isinstance(row.get("findings"), list)
            and all(
                isinstance(item, dict) and isinstance(item.get("check_name"), str)
                for item in row["findings"]
            )
            for row in data["results"]
        )
    )


def collect_report(directory):
    """Read at most 8 MiB of UTF-8 JSON from one fresh invocation."""
    try:
        if directory.is_symlink():
            return None
        with os.scandir(directory) as entries:
            (name,) = (
                entry.name for entry in entries if REPORT_NAME.fullmatch(entry.name)
            )
        return read_report(directory / name)
    except (OSError, ValueError):
        return None


def read_report(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(fd)
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_nlink != 1
                or info.st_size > REPORT_LIMIT
            ):
                return None
            original = stream.read(REPORT_LIMIT + 1)
        if len(original) > REPORT_LIMIT:
            return None
        data = json.loads(
            original.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=_finite,
            parse_float=_finite,
        )
        if _compatible(data):
            return RawReport(original, hashlib.sha256(original).hexdigest(), data)
    except (OSError, ValueError, RecursionError):
        return None
    return None


@dataclass(frozen=True)
class RunResult:
    outcome: str
    returncode: int | None
    stdout: str = ""
    stderr: str = ""
    report: RawReport | None = field(default=None, repr=False)

    @property
    def finding_exit(self):
        return (
            self.outcome == "completed"
            and self.returncode == 1
            and self.report is not None
            and self.report.data["overall_status"] == "failed"
            and not self.report.data["overall_passed"]
        )


def _redact(data):
    message = data.decode(errors="replace")
    for name, value in os.environ.items():
        if value and re.search("KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL", name, re.I):
            message = message.replace(value, "[redacted]")
    return re.sub(
        r"(?i)(?:bearer |(?:token|secret|password|key)\s*[:=]\s*|sk-)[^\s]+",
        "[redacted]",
        message,
    )[:LOG_LIMIT]


def _launch(
    argv: list[str], search: str, cwd: Path, timeout: float, cancel: Event | None
):
    deadline = time.monotonic() + timeout
    if cancel and cancel.is_set():
        return RunResult("cancelled", None)
    with (
        TemporaryDirectory(dir=cwd.parent) as home,
        selectors.DefaultSelector() as pipes,
    ):
        try:
            child = subprocess.Popen(
                argv,
                shell=False,
                start_new_session=True,
                cwd=cwd,
                env={"HOME": home, "PATH": search},
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
        except OSError:
            return RunResult("failed", None)
        with child:
            stdout, stderr = bytearray(), bytearray()
            try:
                pipes.register(child.stdout, selectors.EVENT_READ, stdout)
                pipes.register(child.stderr, selectors.EVENT_READ, stderr)
                while True:
                    if cancel and cancel.is_set():
                        outcome = "cancelled"
                        break
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        outcome = "timed out"
                        break
                    interval = min(remaining, 0.05)
                    if not pipes.get_map():
                        try:
                            child.wait(timeout=interval)
                        except subprocess.TimeoutExpired:
                            continue
                        outcome = "completed"
                        break
                    for key, _ in pipes.select(interval):
                        chunk = os.read(key.fd, 65536)
                        if not chunk:
                            pipes.unregister(key.fd)
                        else:
                            key.data.extend(chunk[: LOG_LIMIT - len(key.data)])
            finally:
                if child.returncode is None:
                    try:
                        os.killpg(child.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    child.wait()
            return RunResult(
                outcome, child.returncode, _redact(stdout), _redact(stderr)
            )


def validate(inventory: Inventory, staged: Staged, *, timeout=180, cancel=None):
    try:
        before = staged.output.lstat()
        if not stat.S_ISDIR(before.st_mode) or any(staged.output.iterdir()):
            return RunResult("failed", None)
    except OSError:
        return RunResult("failed", None)
    result = _launch(
        inventory.scan_command(staged), inventory.search, staged.cwd, timeout, cancel
    )
    try:
        if os.path.samestat(before, staged.output.lstat()):
            return replace(result, report=collect_report(staged.output))
    except OSError:
        pass
    return result


def probe(trees, override=None, *, search=None, timeout=10, cancel=None):
    roots = tuple(Path(tree).resolve() for tree in trees)

    def trusted(path):
        return not any(path.is_relative_to(root) for root in roots)

    directories = []
    for entry in (os.environ.get("PATH", "") if search is None else search).split(
        os.pathsep
    ):
        path = Path(entry)
        if path.is_absolute() and trusted(path.resolve()):
            directories.append(path.resolve())
    safe_path = os.pathsep.join(map(str, directories))

    def locate(name, configured=None):
        candidates = (
            [Path(configured)]
            if configured is not None
            else [directory / name for directory in directories]
        )
        for candidate in candidates:
            if not candidate.is_absolute():
                raise ProbeError(
                    "Configure an absolute evaluator path outside selected trees."
                )
            resolved = candidate.resolve()
            if not trusted(resolved):
                raise ProbeError(
                    f"Unsafe {name}. Move the executable outside selected trees."
                )
            if resolved.is_file() and os.access(resolved, os.X_OK):
                return resolved
        if name == "skillevaluator":
            raise ProbeError(
                "Missing evaluator. Configure SkillEvaluator 1.5.0 outside inputs."
            )
        raise ProbeError(f"Unavailable scanner. Provision {name} on an absolute PATH.")

    def version(binary, flag, pattern):
        with TemporaryDirectory(dir="/tmp") as work:
            result = _launch(
                [str(binary), flag], safe_path, Path(work), timeout, cancel
            )
        if result.outcome != "completed":
            raise ProbeError(f"Version probe {result.outcome}.")
        if result.returncode:
            raise ProbeError("Version probe failed. Check tool permissions and setup.")
        match = re.fullmatch(pattern, result.stdout.strip())
        if not match:
            raise ProbeError(
                "Malformed version probe. Check the installed tool distributions."
            )
        return match[1]

    binary = locate("skillevaluator", override)
    if (
        version(binary, "--version", r"skillevaluator, version (\d+\.\d+\.\d+)")
        != VERSION
    ):
        raise ProbeError("Unsupported evaluator. Install SkillEvaluator 1.5.0.")
    scanners = []
    for name, flag in (("skillspector", "--version"), ("gitleaks", "version")):
        path = locate(name)
        observed = version(
            path, flag, rf"(?i)(?:{name}[ ,]+(?:version )?)?v?(\d+\.\d+\.\d+)"
        )
        scanners.append((name, path, observed))
    return Inventory(binary, safe_path, tuple(scanners))
