"""Direct validation summaries over uniquely resolved retained functions."""

import ast
from collections.abc import Sequence

from code_scout.invariant.cfg import build_cfg
from code_scout.invariant.flow import Evidence, _walk


def summarize(
    call: ast.Call,
    position: int,
    candidates: Sequence[ast.FunctionDef],
    predicates: set[ast.Call],
    resolve=None,
) -> Evidence:
    """Supply candidate definitions and resolved predicate nodes from one snapshot."""
    unknown = Evidence("unknown")
    if (
        len(candidates) != 1
        or call.keywords
        or any(isinstance(arg, ast.Starred) for arg in call.args)
    ):
        return unknown
    function = candidates[0]
    args = function.args
    parameters = args.posonlyargs + args.args
    if (
        function.decorator_list
        or isinstance(function, ast.AsyncFunctionDef)
        or not 0 <= position < len(call.args) <= len(parameters)
        or len(call.args) < len(parameters) - len(args.defaults)
        or any(default is None for default in args.kw_defaults)
        or not isinstance(call.args[position], ast.Name)
        or any(
            isinstance(node, (ast.Yield, ast.YieldFrom)) for node in ast.walk(function)
        )
    ):
        return unknown
    return _walk(
        build_cfg(function), None, parameters[position].arg, predicates, resolve
    )


def investigate(
    call,
    position,
    definitions,
    predicates,
    *,
    snapshot,
    predicate,
    cache=None,
    depth=4,
    limit=100,
):
    """Analyze pinned call-to-candidate mappings. Return evidence and logical cost."""
    cache = {} if cache is None else cache
    expanded = set()
    active = set()
    unknown = Evidence("unknown")

    def visit(node, index, remaining):
        candidates = definitions.get(node, ())
        if len(candidates) != 1 or remaining <= 0:
            return unknown
        function = candidates[0]
        binding = (function, index)
        if binding in active or (binding not in expanded and len(expanded) >= limit):
            return unknown
        expanded.add(binding)
        key = (
            snapshot,
            function,
            tuple(node.args),
            tuple(node.keywords),
            index,
            predicate,
            frozenset(predicates),
            "helpers/1",
            remaining,
            limit - len(expanded),
            frozenset(expanded),
            frozenset(active),
        )
        if key in cache:
            result, work = cache[key]
            expanded.update(work)
            return result
        active.add(binding)
        result = summarize(
            node,
            index,
            candidates,
            predicates,
            resolve=lambda child, i: visit(child, i, remaining - 1),
        )
        active.remove(binding)
        cache[key] = result, frozenset(expanded)
        return result

    result = visit(call, position, depth)
    return result, len(expanded)
