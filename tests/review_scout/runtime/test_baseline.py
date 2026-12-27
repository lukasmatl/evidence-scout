"""Sanitized reductions of T2 and T3. Diagnostics are recorded, never executed."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).parents[1]
CASES = {
    "T2": ("60", "45", "expected 60, received 45"),
    "T3": (
        "{ billedMinutes: minutes }",
        "{ duration: String(minutes) }",
        "index.ts(2,20): error TS2339: Property 'billedMinutes' does "
        "not exist on type '{ duration: string; }'.",
    ),
}


@pytest.fixture
def repo(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    root = tmp_path / "workspace"
    root.mkdir()
    env = dict(
        PATH=os.environ["PATH"],
        HOME=str(home),
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
        GIT_TERMINAL_PROMPT="0",
        PYTHONDONTWRITEBYTECODE="1",
        COLUMNS="80",
        PYTHONPATH=str(HERE.parents[1] / "src"),
        UV_OFFLINE="1",
    )

    def run(*args):
        return subprocess.run(
            args, cwd=root, env=env, capture_output=True, text=True, check=True
        ).stdout.replace(str(tmp_path), "<tmp>")

    def git(*args):
        return run(
            "git",
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=test@example.invalid",
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            "commit.gpgSign=false",
            *args,
        )

    git("init", "-q", "-b", "main")
    return root, git, run


def stage_case(repo, case):
    root, git, _ = repo
    before, after, diagnostic = CASES[case]
    producer = root / "pricing.ts"
    consumer = (
        "import { price } from './pricing';\nconsole.log(price(45)"
        + (".billedMinutes" if case == "T3" else "")
        + ");\n"
    )
    (root / "index.ts").write_text(consumer)
    template = "export const price = (minutes: number) => %s;\n"
    producer.write_text(template % before)
    git("add", ".")
    git("commit", "-qm", "baseline")
    producer.write_text(template % after)
    git("add", "pricing.ts")
    return consumer, template, before, after, diagnostic


@pytest.mark.parametrize("case", CASES)
def test_staged_case(repo, case):
    _, git, _ = repo
    consumer, template, before, after, diagnostic = stage_case(repo, case)
    assert git("diff", "--cached", "--name-only") == "pricing.ts\n"
    assert git("show", "HEAD:index.ts") == git("show", ":index.ts") == consumer
    assert git("show", "HEAD:pricing.ts") == template % before
    assert git("show", ":pricing.ts") == template % after
    assert ("TS2339" in diagnostic) == (case == "T3")


@pytest.mark.parametrize(
    "cli,args",
    [
        ("factory", ["equip", "catalog", "--json"]),
        ("code-scout", ["status", "--format", "json"]),
    ],
)
def test_compatibility(repo, cli, args):
    _, _, run = repo
    binary = Path(sys.executable).with_name(cli)
    help_text = run(binary, "--help")
    payload = json.loads(run(binary, *args))
    snapshot = HERE / (cli + ".json")
    actual = {"help": help_text, "response": payload}
    assert actual == json.loads(snapshot.read_text())
