import ast
from textwrap import indent

import pytest

from code_scout.invariant.cfg import build_cfg
from code_scout.invariant.flow import check_guard


@pytest.mark.parametrize(
    "body,status",
    [
        ("if not valid(x): return\nsend(x)", "supported"),
        ("if valid(x): send(x)", "supported"),
        ("if flag:\n if not valid(x): return\nsend(x)", "bypass"),
        ("if not valid(y): return\nsend(x)", "bypass"),
        ("if not valid(x): return\nx=y\nsend(x)", "bypass"),
        ("if valid(x): pass\nelse: pass\nsend(x)", "bypass"),
        ("if valid(x):\n if not valid(x): send(x)", "unreachable"),
        ("return\nsend(x)", "unreachable"),
        ("if not valid(x): return\nx.a=1\nsend(x)", "unknown"),
        ("while flag: send(x)", "unknown"),
        ("try: send(x)\nexcept: pass", "unknown"),
    ],
)
def test_guard(body, status):
    function = ast.parse("def f(x,y,flag):\n" + indent(body, "    ")).body[0]
    calls = [n for n in ast.walk(function) if isinstance(n, ast.Call)]
    site = next(n for n in calls if n.func.id == "send")
    evidence = check_guard(build_cfg(function), site, 0, set(calls) - {site})
    assert evidence.status == status
    if status == "bypass" and body.startswith("if flag"):
        assert evidence.branches[0][1] is False
