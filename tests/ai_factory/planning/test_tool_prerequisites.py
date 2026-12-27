"""Public prerequisite contracts and isolated external executable probes."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from ai_factory.commands.cli import main
from ai_factory.skills.tool_prerequisites import run_tool

BASELINE = Path(__file__).parents[1] / "fixtures" / "baseline"


def install(path, name, body, mode=0o700):
    script = path / name
    script.write_text(f"#!{sys.executable}\n{body}\n")
    script.chmod(mode)
    return script


@pytest.mark.parametrize("tool", ["scout", "archify", "dependency-cruiser"])
def test_require_missing(tool, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("PATH", str(tmp_path))
    fixtures = json.loads((BASELINE / "raw.json").read_text())
    expected = json.loads((BASELINE / "normalized.json").read_text())[f"missing-{tool}"]
    args = fixtures[f"missing-{tool}"]["argv"]
    assert main(args) == expected["exit"]
    result = json.loads(capsys.readouterr().out)
    assert sorted(result) == expected["keys"]
    assert [item["code"] for item in result["diagnostics"]] == expected["diagnostics"]
    assert result["writeSet"] == []


@pytest.mark.parametrize("tool,name", [("scout", "code-scout"), ("archify", "archify")])
def test_availability_only(tool, name, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("PATH", str(tmp_path))
    script = install(tmp_path, name, "raise SystemExit(99)", mode=0o600)
    args = [tool, "require", "--operation", "test; operation", "--json"]
    assert main(args) == 2
    capsys.readouterr()
    script.chmod(0o700)
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["diagnostics"] == []


@pytest.mark.parametrize(
    "body,code",
    [
        ("print('18.9.1')", None),
        ("print('18.9.0')", "UNSUPPORTED"),
        ("print('{}')", "INVALID_OUTPUT"),
        ("print('18.9.1'); raise SystemExit(7)", "FAILED"),
    ],
)
def test_dependency_version(body, code, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("PATH", str(tmp_path))
    install(
        tmp_path,
        "depcruise",
        (
            "import os, sys\n"
            "assert sys.argv[1:] == ['--version']\n"
            "assert os.getcwd() == os.environ['HOME']\n"
            "assert 'NODE_OPTIONS' not in os.environ\n"
            "print('noise', file=sys.stderr)\n" + body
        ),
    )
    monkeypatch.setenv("NODE_OPTIONS", "ignored")
    assert main(["dependency-cruiser", "require", "--json"]) == (2 if code else 0)
    capture = capsys.readouterr()
    result = json.loads(capture.out)
    assert capture.err == ""
    assert [d["code"] for d in result["diagnostics"]] == (
        [f"DEPENDENCY_CRUISER_{code}"] if code else []
    )


def test_raw_streams_and_limits(tmp_path):
    result = run_tool(
        [
            sys.executable,
            "-c",
            "import sys; print('out'); print('err', file=sys.stderr); sys.exit(7)",
        ],
        cwd=tmp_path,
    )
    assert (result.returncode, result.stdout, result.stderr) == (7, b"out\n", b"err\n")
    with pytest.raises(ValueError, match="output limit"):
        run_tool(
            [sys.executable, "-c", "print('x'*1000)"], cwd=tmp_path, output_limit=10
        )
    with pytest.raises(subprocess.TimeoutExpired):
        run_tool(
            [sys.executable, "-c", "import time; time.sleep(10)"],
            cwd=tmp_path,
            timeout=0.1,
        )


def test_skill_helper(tmp_path, monkeypatch, capsys):
    from ai_factory.skills.skill_tools import main as helper

    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["helper", "require-code-scout", "factory-story"])
    assert helper() == 1
    capture = capsys.readouterr()
    assert not capture.out
    assert capture.err.startswith("CODE_SCOUT_REQUIRED:")
    install(tmp_path, "code-scout", "raise SystemExit(99)")
    assert helper() == 0
    assert json.loads(capsys.readouterr().out) == {
        "operation": "factory-story",
        "available": True,
    }
