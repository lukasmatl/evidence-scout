"""External executable checks and bounded, separate process streams."""

import os
import re
import selectors
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path

from ..utils.diagnostics import diagnostic

DEPENDENCY_CRUISER_VERSION = "18.9.1"
OUTPUT_LIMIT = 8 * 1024 * 1024


def executable(name):
    path = shutil.which(name, path=os.environ.get("PATH", "/usr/bin:/bin"))
    if path is not None and Path(path).is_file():
        return os.path.abspath(path)
    return None


def run_tool(argv, *, cwd, timeout=30, env=None, output_limit=OUTPUT_LIMIT):
    """Capture raw stdout/stderr with a shared byte limit and process deadline."""
    deadline = time.monotonic() + timeout
    with subprocess.Popen(
        argv,
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    ) as process:
        streams = {process.stdout: bytearray(), process.stderr: bytearray()}
        size = 0
        try:
            with selectors.DefaultSelector() as selector:
                for stream in streams:
                    selector.register(stream, selectors.EVENT_READ)
                while selector.get_map():
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise subprocess.TimeoutExpired(argv, timeout)
                    for key, _ in selector.select(remaining):
                        chunk = os.read(key.fd, 65536)
                        if not chunk:
                            selector.unregister(key.fileobj)
                            continue
                        size += len(chunk)
                        if size > output_limit:
                            raise ValueError("External tool exceeded its output limit")
                        streams[key.fileobj].extend(chunk)
            status = process.wait(timeout=max(0, deadline - time.monotonic()))
            return subprocess.CompletedProcess(
                argv,
                status,
                bytes(streams[process.stdout]),
                bytes(streams[process.stderr]),
            )
        finally:
            # Descendants may retain the pipes even after the direct child exits.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


def prerequisite(tool, operation):
    """Availability for Scout/Archify; exact tested version for depcruise."""
    if tool == "scout":
        name = "code-scout"
        code = "CODE_SCOUT"
        guidance = (
            f"Code Scout is required for {operation}. "
            "Install code-scout and make it executable on PATH."
        )
    elif tool == "archify":
        name = "archify"
        code = "ARCHIFY"
        guidance = (
            f"Archify is required for {operation}. Install Archify 3.3.5 "
            "using docs/guides/archify.md and make archify executable on PATH."
        )
    else:
        name = "depcruise"
        code = "DEPENDENCY_CRUISER"
        guidance = (
            "dependency-cruiser is required for version. Install dependency-cruiser "
            f"{DEPENDENCY_CRUISER_VERSION} using docs/guides/dependency-cruiser.md "
            "and make depcruise executable on PATH."
        )
    path = executable(name)
    if path is None:
        return [diagnostic(f"{code}_REQUIRED", guidance)]
    if tool != "dependency-cruiser":
        return []

    # The optional Node tool runs in a disposable directory with only normalized
    # PATH and local temporary configuration, matching the baseline version probe.
    with tempfile.TemporaryDirectory(prefix="factory-dependency-cruiser-") as cwd:
        cwd = os.path.realpath(cwd)
        env = {
            "PATH": os.pathsep.join(
                os.path.abspath(part)
                for part in os.environ.get("PATH", "/usr/bin:/bin").split(os.pathsep)
            ),
            "HOME": cwd,
            "TMPDIR": cwd,
            "LANG": "C",
            "LC_ALL": "C",
        }
        try:
            result = run_tool([path, "--version"], cwd=cwd, env=env)
        except (FileNotFoundError, PermissionError):
            return [diagnostic(f"{code}_REQUIRED", guidance)]
        except subprocess.TimeoutExpired:
            return [
                diagnostic(f"{code}_TIMEOUT", "dependency-cruiser version timed out.")
            ]
        except ValueError:
            return [
                diagnostic(
                    f"{code}_INVALID_OUTPUT", "Invalid depcruise version output."
                )
            ]
        except OSError:
            return [
                diagnostic(
                    f"{code}_FAILED", "dependency-cruiser version could not start."
                )
            ]
    if result.returncode:
        return [
            diagnostic(
                f"{code}_FAILED",
                f"dependency-cruiser version failed (exit {result.returncode}).",
            )
        ]
    version = result.stdout.decode("utf-8", errors="replace").strip()
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:[-+][\w.-]+)?", version, re.ASCII):
        return [
            diagnostic(f"{code}_INVALID_OUTPUT", "Invalid depcruise version output.")
        ]
    if version != DEPENDENCY_CRUISER_VERSION:
        return [
            diagnostic(
                f"{code}_UNSUPPORTED",
                f"Unsupported dependency-cruiser version {version}. "
                f"Install the tested version {DEPENDENCY_CRUISER_VERSION}.",
            )
        ]
    return []
