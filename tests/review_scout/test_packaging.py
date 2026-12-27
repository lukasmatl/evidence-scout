import ast
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"


def test_wheel():
    config = tomllib.loads((ROOT / "pyproject.toml").read_text())
    assert config["project"]["scripts"] == {
        "factory": "ai_factory.commands.cli:main",
        "code-scout": "code_scout.commands.cli:app",
        "invariant-scout": "code_scout.commands.cli:invariant_main",
        "review-scout": "review_scout.commands.cli:main",
    }
    wheel = config["tool"]["hatch"]["build"]["targets"]["wheel"]
    assert wheel["sources"]["packages/scout-core/src"] == "scout_core"
    assert set(wheel["only-include"]) == {
        "src/code_scout",
        "src/ai_factory",
        "src/review_scout",
        "packages/scout-core/src",
    }


def imports(package):
    for path in (SRC / package).rglob("*.py"):
        if "assets" in path.parts:
            continue
        for node in ast.walk(ast.parse(path.read_bytes())):
            if isinstance(node, ast.Import):
                yield from (alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                yield node.module


def test_ownership():
    review = SRC / "review_scout"
    assert {p.name for p in review.glob("*.py")} == {
        "__init__.py",
        "consent.py",
        "investigator.py",
        "model_context.py",
    }
    assert {
        p.name for p in review.iterdir() if p.is_dir() and p.name != "__pycache__"
    } == {"commands", "planning", "findings"}
    for init in review.rglob("__init__.py"):
        assert not init.read_bytes().strip()
    modules = set(imports("review_scout"))
    assert {"code_scout.impact.report", "code_scout.impact.git"} <= modules
    assert "code_scout" not in modules
    assert not any(
        m.startswith(("code_scout.runtime", "code_scout.engines", "ai_factory"))
        for m in modules
    )
    for owner in ("code_scout", "ai_factory"):
        assert all(m.split(".")[0] != "review_scout" for m in imports(owner))
