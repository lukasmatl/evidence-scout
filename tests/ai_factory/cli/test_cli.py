"""Installed CLI parity against captured TypeScript streams."""

import base64
import json
import subprocess
import sys
from pathlib import Path

import pytest

from ai_factory.commands.options import CENTER_HELP, parse_invocation
from ai_factory.utils.diagnostics import command_result, diagnostic
from scout_core.storage_help import STORAGE_HELP

RAW = json.loads(
    (Path(__file__).parents[1] / "fixtures" / "baseline" / "raw.json").read_text()
)


def run(args, cwd):
    executable = Path(sys.executable).with_name("factory")
    return subprocess.run(
        [str(executable), *args], cwd=cwd, capture_output=True, text=True
    )


@pytest.mark.parametrize(
    "name", [name for name in RAW if name == "help" or name.startswith("help-")]
)
def test_help(name, tmp_path):
    result = run(RAW[name]["argv"], tmp_path)
    assert result.returncode == 0
    assert (
        result.stdout.replace(STORAGE_HELP + "\n", "")
        .replace(CENTER_HELP + "\n", "")
        .replace("  [--dry-run]\n", "")
        .replace("  [--behavior-sample]\n", "")
        == RAW[name]["stdout"]
    )
    assert result.stderr == ""


@pytest.mark.parametrize(
    "name",
    [
        "version",
        "unknown-command",
        "unknown-option",
        "terminal-invalid",
        "missing-flag",
        "missing-evidence",
        "malformed-evidence",
    ],
)
def test_diagnostics(name, tmp_path):
    (tmp_path / "malformed.json").write_text("{")
    fixture = RAW[name]
    result = run(fixture["argv"], tmp_path)
    assert result.returncode == fixture["exit"]
    assert (
        result.stderr.replace(STORAGE_HELP + "\n", "").replace(CENTER_HELP + "\n", "")
        == fixture["stderr"]
    )
    if fixture["stdout"]:
        assert json.loads(result.stdout) == json.loads(fixture["stdout"])
    else:
        assert result.stdout == ""


@pytest.mark.parametrize(
    "args",
    [
        ["assess", "--repo=", "--repo", "a"],
        ["assess", "--workspace", ".", "--workspace", "."],
        ["assess", "--json=true"],
        ["status", "--offline"],
        ["doctor", "--workspace", "."],
        ["init", "apply", "--workspace", ".", "--plan", "p", "--approval", "a"],
        ["update", "--workspace", ".", "--plan"],
        ["remove", "skill", "--workspace", ".", "--plan", "--bundle", "b"],
        ["preflight", "--workspace", ".", "--ledger", "l"],
        ["architecture", "render", "--format", "pdf"],
        ["assess", "--work", "."],
        ["assess", "--dry-run"],
    ],
)
def test_invalid_options(args):
    assert parse_invocation(args) is None


def test_dry_run_stub(tmp_path):
    fixture = RAW["design"]
    images = json.loads(
        (
            Path(__file__).parents[1] / "fixtures" / "baseline" / "images.json"
        ).read_text()
    )["fresh-inputs"]
    for name in ("mapping.json", "selection.json"):
        (tmp_path / name).write_bytes(base64.b64decode(images[name]["bytes"]))
    (tmp_path / "assessment.json").write_text(RAW["assess"]["stdout"])
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    result = run([*fixture["argv"], "--dry-run"], tmp_path)
    output = json.loads(result.stdout)
    expected = json.loads(fixture["stdout"])
    assert result.returncode == fixture["exit"]
    assert result.stderr == ""
    for key in ("schemaVersion", "command", "phase", "status", "exitCode", "writeSet"):
        assert output[key] == expected[key]
    assert output["diagnostics"][0]["code"] == "dry-run-stub"
    assert before == {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    result = run(fixture["argv"], tmp_path)
    assert result.returncode == 2
    assert json.loads(result.stdout)["diagnostics"][0]["code"] == "out-of-scope-root"


@pytest.mark.parametrize("code", [64, 5, 2, 4, 3, 1, 0])
def test_exit_precedence(code):
    precedence = [64, 5, 2, 4, 3, 1, 0]
    diagnostics = [
        diagnostic("test", "test", item)
        for item in reversed(precedence[precedence.index(code) :])
    ]
    assert command_result("assess", "plan", diagnostics)["exitCode"] == code


def test_legacy_imports_and_independent_utilities(tmp_path):
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-c",
            """
import importlib
import sys
from pathlib import Path

import ai_factory

assert not any(
    name.startswith(("ai_factory.commands", "ai_factory.skills"))
    for name in sys.modules
)
assert {path.name for path in Path(ai_factory.__file__).parent.glob("*.py")} == {
    "__init__.py", "asset_store.py", "skill_tools.py",
}
from ai_factory.diagnostics import diagnostic
from ai_factory import diagnostics
assert diagnostic is diagnostics.diagnostic

for name in ("diagnostics", "serialization", "scope"):
    legacy = importlib.import_module(f"ai_factory.{name}")
    current = importlib.import_module(f"ai_factory.utils.{name}")
    for symbol in legacy.__all__:
        assert getattr(legacy, symbol) is getattr(current, symbol)
assert not any(
    name.startswith("ai_factory.commands") for name in sys.modules
)

for package, names in (
    ("planning", ("assessment", "design", "design_catalog")),
    ("initialization", ("init_plan", "init_publication", "scaffold_files")),
    ("equip", ("equip_discovery", "equip_plan", "equip_publication", "equip_reverse")),
    ("lifecycle", ("inspection", "maintenance", "setup_transaction")),
    ("skills", (
        "skill_artifacts", "skill_input", "skill_policy", "skill_tickets",
        "skill_tools", "skill_verify", "tool_prerequisites",
    )),
):
    for name in names:
        legacy = importlib.import_module(f"ai_factory.{name}")
        current = importlib.import_module(f"ai_factory.{package}.{name}")
        for symbol in legacy.__all__:
            assert getattr(legacy, symbol) is getattr(current, symbol)
assert not any(
    name.startswith("ai_factory.commands") for name in sys.modules
)

for name in ("registry", "options", "cli"):
    legacy = importlib.import_module(f"ai_factory.{name}")
    current = importlib.import_module(f"ai_factory.commands.{name}")
    for symbol in legacy.__all__:
        assert getattr(legacy, symbol) is getattr(current, symbol)
""",
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
