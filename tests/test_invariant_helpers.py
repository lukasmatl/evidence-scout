import ast

import pytest

from code_scout.invariant.summary import investigate


@pytest.mark.parametrize(
    "body,depth,limit,status",
    [
        ("if not valid(y): raise ValueError", 2, 2, "supported"),
        ("return valid(y)", 4, 100, "bypass"),
        ("wrap(y)", 4, 100, "unknown"),
        ("return valid(y)", 1, 100, "unknown"),
        ("return valid(y)", 4, 1, "unknown"),
    ],
)
def test_recursive(body, depth, limit, status):
    root, wrapper, leaf = ast.parse(
        f"wrap(record)\ndef wrap(x): check(False,x)\ndef check(flag,y):\n    {body}"
    ).body
    calls = [
        n for f in (root, wrapper, leaf) for n in ast.walk(f) if isinstance(n, ast.Call)
    ]
    definitions = {
        n: [wrapper if n.func.id == "wrap" else leaf]
        for n in calls
        if n.func.id != "valid"
    }
    predicates = set(calls) - definitions.keys()
    cache = {}

    def run():
        return investigate(
            root.value,
            0,
            definitions,
            predicates,
            snapshot="s",
            predicate="valid",
            cache=cache,
            depth=depth,
            limit=limit,
        )

    result, cost = run()
    assert result.status == status
    assert cost == min(depth, limit, 2)
    assert run() == (result, cost)
    if status == "supported":
        assert result.helpers == ((2, 13, 2, 27),)
        assert result.branches
