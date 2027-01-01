import json
import os
import sys
import threading
import time
from pathlib import Path

import pytest

from ai_factory.equip.evaluate import resolve_targets
from ai_factory.evaluation.skillevaluator import LOG_LIMIT, Inventory, validate
from ai_factory.evaluation.snapshot import stage


@pytest.fixture
def tool(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("OPENAI_API_KEY", "private-value")
    monkeypatch.setenv("PROJECT_CONFIG", "ambient")
    binary = tmp_path / "fake evaluator"
    binary.write_text(
        f"#!{sys.executable}\n"
        + """
import json, os, sys, subprocess
from pathlib import Path
output = Path(sys.argv[-1])
assert not list(output.iterdir())
assert not sys.stdin.read()
if Path(sys.argv[2]).name == "stall":
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    (output / "pid").write_text(str(child.pid))
    child.wait()
(output / "record").write_text(json.dumps([sys.argv, os.getcwd(), dict(os.environ)]))
for stream in (sys.stdout, sys.stderr):
    stream.write("private-value token=hidden " + "x"*500000)
"""
    )
    binary.chmod(0o700)
    return Inventory(binary, "/bin", ())


def test_validation(tmp_path, tool):
    outputs = set()
    for name in ("first skill", "second skill"):
        source = tmp_path / name
        source.mkdir()
        (source / "SKILL.md").touch()
        with stage(resolve_targets(tmp_path, path=source)[0], tmp_path) as staged:
            result = validate(tool, staged)
            assert result.outcome == "completed" and result.returncode == 0
            argv, cwd, env = json.loads((staged.output / "record").read_text())
            assert argv == [
                str(tool.executable),
                "validate",
                str(staged.skill),
                "--tiers",
                "1",
                "--no-llm",
                "--report",
                "json",
                "--output-dir",
                str(staged.output),
            ]
            assert Path(cwd) == staged.cwd
            assert Path(env["HOME"]).parent == staged.cwd.parent
            assert env["PATH"] == "/bin"
            assert not {"OPENAI_API_KEY", "PROJECT_CONFIG"} & env.keys()
            outputs.add(staged.output)
            for log in (result.stdout, result.stderr):
                assert 0 < len(log) <= LOG_LIMIT
                assert log.startswith("[redacted] [redacted]")
    assert len(outputs) == 2


@pytest.mark.parametrize("cancelled", [True, False])
def test_stop_group(tmp_path, tool, cancelled):
    source = tmp_path / "stall"
    source.mkdir()
    (source / "SKILL.md").touch()
    with stage(resolve_targets(tmp_path, path=source)[0], tmp_path) as staged:
        cancel = threading.Event()
        timer = threading.Timer(0.7, cancel.set)
        if cancelled:
            timer.start()
        try:
            result = validate(
                tool, staged, timeout=3 if cancelled else 0.7, cancel=cancel
            )
        finally:
            timer.cancel()
        assert result.outcome == ("cancelled" if cancelled else "timed out")
        pid = int((staged.output / "pid").read_text())
        for _ in range(100):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return
            time.sleep(0.01)
        pytest.fail("descendant survived")
