"""Protect the independently released packages in the shared source tree."""

import ast
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = {"ai_factory", "code_scout"}
FACTORY_ROOT_FILES = {"__init__.py", "asset_store.py", "skill_tools.py"}


def test_only_authoritative_source_trees():
    """Include new files, while ignoring local virtualenvs and caches."""
    paths = (
        subprocess.check_output(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            cwd=ROOT,
        )
        .decode()
        .split("\0")
    )
    duplicates = []
    for name in set(paths) - {""}:
        path = Path(name)
        if not (ROOT / path).is_file() or path.suffix != ".py":
            continue
        parts = path.parts[:-1]
        # The authoritative source roots and Factory test package are permitted.
        if parts[:2] in {("src", p) for p in PACKAGES} | {("tests", "ai_factory")}:
            parts = parts[2:]
        if PACKAGES.intersection(parts):
            duplicates.append(name)
    assert duplicates == []
    assert not any(
        (ROOT / path).is_file()
        for path in paths
        if Path(path).is_relative_to("members/factory")
    )


def test_factory_flat_module_allowlist():
    assert {
        path.name for path in (ROOT / "src/ai_factory").glob("*.py")
    } == FACTORY_ROOT_FILES


def test_runtime_packages_do_not_import_each_other():
    """The public CLI on PATH is the distribution integration boundary."""
    violations = []
    for package in PACKAGES:
        other = next(iter(PACKAGES - {package}))
        for path in (ROOT / "src" / package).rglob("*.py"):
            if "assets" in path.relative_to(ROOT / "src" / package).parts:
                continue
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0:
                    names = [node.module or ""]
                else:
                    continue
                if any(name.split(".")[0] == other for name in names):
                    violations.append(f"{path.relative_to(ROOT)}:{node.lineno}")
    assert violations == []
