import os
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize("args, expected", [([], 1), (["--integration"], 75)])
def test_unavailable_install(tmp_path, args, expected):
    uv = tmp_path / "uv"
    uv.write_text('#!/bin/sh\ntest "$HOME" != "$OLD_HOME" || exit 0\nexit 2\n')
    uv.chmod(0o700)
    script = Path(__file__).resolve().parents[3] / "scripts/capture_evaluator.py"
    result = subprocess.run(
        [sys.executable, script, *args],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        env=dict(
            os.environ,
            HOME=str(tmp_path),
            OLD_HOME=str(tmp_path),
            TMPDIR=str(tmp_path),
            PATH=str(tmp_path),
        ),
    )
    assert result.returncode == expected
    if not args:
        assert "Evaluator unavailable" in result.stderr
    assert not (Path(result.stdout.strip()) / "version.json").exists()


def test_contract_branches(tmp_path, monkeypatch):
    import json
    import runpy

    from ai_factory.evaluation.normalize import BASELINE

    monkeypatch.setenv("HOME", str(tmp_path))
    script = Path(__file__).resolve().parents[3] / "scripts/capture_evaluator.py"
    verify = runpy.run_path(str(script))["verify"]
    for name in ("valid", "invalid"):
        raw = json.loads(
            (Path(__file__).parent / "fixtures" / f"{name}.json").read_bytes()
        )
        failed = name == "invalid"
        record = {"checks": dict.fromkeys(BASELINE, True), "exitCode": int(failed)}
        target = {
            "execution": "complete",
            "decision": "block" if failed else "warn",
            "coverage": {"required": len(BASELINE), "completed": len(BASELINE)},
        }
        assert verify(raw, record, target) is failed
        with pytest.raises(AssertionError):
            verify(raw, dict(record, exitCode=7), target)
        with pytest.raises(SystemExit) as unavailable:
            verify(dict(raw, results=[]), record, target)
        assert unavailable.value.code == 75


def test_preinstalled_only(tmp_path):
    script = Path(__file__).resolve().parents[3] / "scripts/capture_evaluator.py"
    marker = tmp_path / "installed"
    uv = tmp_path / "uv"
    uv.write_text(f'#!/bin/sh\ntouch "{marker}"\necho private\n')
    uv.chmod(0o700)
    for name in ("missing", "skillevaluator"):
        if name == "skillevaluator":
            binary = tmp_path / name
            binary.write_text('#!/bin/sh\necho private\nexit 0\n')
            binary.chmod(0o700)
        result = subprocess.run(
            [sys.executable, script, "--integration", "--tools", tmp_path],
            cwd=tmp_path,
            capture_output=True,
            env={"HOME": str(tmp_path), "TMPDIR": str(tmp_path), "PATH": str(tmp_path)},
        )
        assert result.returncode == 75
        assert not result.stdout and not result.stderr
        assert not marker.exists()
        assert not list(tmp_path.glob("factory probe */install.json"))
