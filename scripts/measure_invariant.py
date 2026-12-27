import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def measure():
    start = time.monotonic()
    phase = "setup"
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        shutil.copytree(
            "src/code_scout",
            root / "src/code_scout",
            ignore=shutil.ignore_patterns("__pycache__"),
            symlinks=True,
        )
        env = dict(
            os.environ,
            PYTHONPATH=os.path.abspath("src"),
            HOME=folder,
            CODE_SCOUT_HOME=str(root / "state"),
        )
        snapshot = ""
        for phase in ("init", "scan", "discover"):
            args = [phase]
            if phase == "discover":
                args = [
                    "invariant",
                    phase,
                    "--snapshot",
                    snapshot,
                    "--scope",
                    "src/code_scout",
                    "--format",
                    "json",
                ]
            with subprocess.Popen(
                [
                    str(Path(sys.executable).with_name("code-scout")),
                    *args,
                    "--workspace",
                    folder,
                ],
                env=env,
                start_new_session=True,
                stdout=subprocess.PIPE,
                text=True,
            ) as process:
                try:
                    output, _ = process.communicate(
                        timeout=90 - (time.monotonic() - start)
                    )
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    process.wait()
                    return dict(
                        status="incomplete",
                        phase=phase,
                        elapsed=time.monotonic() - start,
                    )
                if process.returncode:
                    raise subprocess.CalledProcessError(
                        process.returncode, args, output
                    )
                if phase == "scan":
                    snapshot = next(
                        line.split()[1]
                        for line in output.splitlines()
                        if line.startswith("Snapshot:")
                    )
        return dict(
            status="complete",
            phase=phase,
            elapsed=time.monotonic() - start,
            report=json.loads(output),
        )


if __name__ == "__main__":
    print(json.dumps(measure()))
