import ast
import tomllib
from pathlib import Path

import scout_core

ROOT = Path(__file__).resolve().parents[3]


def test_source_layout():
    core = ROOT / "src/scout_core"
    assert not core.is_symlink()
    assert Path(scout_core.__file__).resolve() == core / "__init__.py"
    assert scout_core.index.__file__
    assert Path(scout_core.index.__file__).resolve() == core / "index.py"
    config = tomllib.loads((ROOT / "pyproject.toml").read_text())
    assert config["tool"]["hatch"]["build"]["dev-mode-dirs"] == [
        "src",
    ]


def test_product_independence():
    products = {"code_scout", "review_scout", "ai_factory"}
    for product in ("review_scout",):
        assert not (ROOT / "src" / product / "__init__.py").read_bytes()
    for path in Path(scout_core.__file__).parent.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_bytes())):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".")[0] not in products, path
            elif isinstance(node, ast.ImportFrom):
                assert (node.module or "").split(".")[0] not in products, path
