"""Path-sensitive guard evidence for pinned Python call nodes."""

import ast
from dataclasses import dataclass

from code_scout.invariant.cfg import Graph, Span


@dataclass(frozen=True)
class Evidence:
    status: str
    branches: tuple[tuple[Span, bool], ...] = ()

    helpers: tuple[Span, ...] = ()


def check_guard(
    graph: Graph,
    site: ast.Call,
    position: int,
    predicates: set[ast.Call],
    *,
    resolve=None,
    readonly=(),
) -> Evidence:
    """Predicates are resolved by the caller against the same inventory."""
    unknown = Evidence("unknown")
    if position < 0 or position >= len(site.args):
        return unknown
    arg = site.args[position]
    if not isinstance(arg, ast.Name):
        return unknown
    return _walk(graph, site, arg.id, predicates, resolve, readonly=readonly)


def _walk(graph, site, argument, predicates, resolve=None, readonly=()):
    unknown = Evidence("unknown")
    pending = [(graph.entry, {}, {}, (), False)]
    chains = {}
    support = set()
    result = Evidence("unreachable")
    # Keep alternatives separate through joins to retain a concrete bypass.
    for _ in range(10000):
        if not pending:
            return (
                Evidence(
                    result.status,
                    tuple(sorted(support)),
                    tuple(span for k in sorted(chains) for span in chains[k]),
                )
                if site is None and result.status == "supported"
                else result
            )
        key, bindings, facts, path, uncertain = pending.pop()
        if key is None and site is not None:
            continue
        node = graph.nodes.get(key)
        stmt = node.statement if node else None
        expression = node.predicate or stmt if node else ast.Pass()
        parts = list(ast.walk(expression))
        version = argument if site is None else bindings.get(argument, argument)
        direct = stmt.value if isinstance(stmt, ast.Expr) else None
        if (
            resolve
            and isinstance(direct, ast.Call)
            and direct not in predicates
            and direct not in readonly
        ):
            for index, arg in enumerate(direct.args):
                if (
                    isinstance(arg, ast.Name)
                    and bindings.get(arg.id, arg.id) == version
                ):
                    child = resolve(direct, index)
                    if child is None:
                        direct = None
                        break
                    if child.status == "unknown":
                        return unknown
                    if child.status == "supported":
                        facts[version] = True
                        chains[key] = (key, *child.helpers)
                        support.update(child.branches)
                    break
            else:
                direct = None
        else:
            direct = None
        uncertain |= bool(node and node.unsupported) or any(
            isinstance(
                part,
                (
                    ast.NamedExpr,
                    ast.Await,
                    ast.Yield,
                    ast.YieldFrom,
                    ast.Lambda,
                    ast.comprehension,
                ),
            )
            or isinstance(part, ast.Call)
            and part is not direct
            and part is not site
            and part not in predicates
            and part not in readonly
            and any(
                isinstance(name, ast.Name) and bindings.get(name.id, name.id) == version
                for name in ast.walk(part)
            )
            for part in parts
        )
        if site is None:
            if uncertain:
                return unknown
            if isinstance(stmt, ast.Raise):
                continue
            if node is None or isinstance(stmt, ast.Return):
                if not facts.get(version):
                    return Evidence("bypass", path)
                support.update(path)
                result = Evidence("supported")
                continue
        if site in parts:
            if uncertain or not (
                expression is site or getattr(stmt, "value", None) is site
            ):
                result = unknown
            elif not facts.get(version):
                return Evidence("bypass", path)
            elif result.status == "unreachable":
                result = Evidence("supported", path)
            continue
        if isinstance(stmt, (ast.Assign, ast.AnnAssign)) and stmt.value is not None:
            targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
            value = stmt.value
            for target in targets:
                if isinstance(target, ast.Name):
                    bindings[target.id] = (
                        bindings.get(value.id, value.id)
                        if isinstance(value, ast.Name)
                        else key
                    )
                else:
                    uncertain = True
        for edge in node.edges:
            choices = path
            updated = facts.copy()
            if edge.truth is not None:
                choices += ((key, edge.truth),)
                if (
                    isinstance(expression, ast.Constant)
                    and bool(expression.value) != edge.truth
                ):
                    continue
                if (
                    isinstance(expression, ast.Call)
                    and expression in predicates
                    and len(expression.args) == 1
                    and isinstance(expression.args[0], ast.Name)
                ):
                    name = expression.args[0].id
                    subject = bindings.get(name, name)
                    if (
                        subject in facts
                        and facts[subject] != edge.truth
                        and not uncertain
                    ):
                        continue
                    updated[subject] = edge.truth
            pending.append((edge.target, bindings.copy(), updated, choices, uncertain))
    return unknown
