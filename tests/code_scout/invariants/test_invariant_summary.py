import ast
from textwrap import indent

import pytest

from code_scout.invariant.summary import summarize


@pytest.mark.parametrize(
    "body,status",
    [
        ("if not valid(item): raise ValueError", "supported"),
        ("return valid(item)", "bypass"),
        ("if skip: return\nif not valid(item): raise ValueError", "bypass"),
        ("nested(item)", "unknown"),
        ("item = other\nif not valid(item): raise ValueError", "bypass"),
    ],
)
def test_normal_returns(body, status):
    helper = ast.parse("def check(flag, item):\n" + indent(body, "    ")).body[0]
    call = ast.parse("check(active, record)").body[0].value
    predicates = {
        node
        for node in ast.walk(helper)
        if isinstance(node, ast.Call) and node.func.id == "valid"
    }
    result = summarize(call, 1, [helper], predicates)
    assert result.status == status
    if status == "supported":
        assert result.branches == (((2, 4, 2, 40), True),)
    assert summarize(call, 1, [helper, helper], predicates).status == "unknown"
