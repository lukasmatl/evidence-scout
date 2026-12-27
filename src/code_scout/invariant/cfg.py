"""Function-local statement graph keyed by AST source spans."""

import ast
from dataclasses import dataclass

Span = tuple[int, int, int, int]


@dataclass(frozen=True)
class Edge:
    target: Span | None  # None denotes normal fallthrough out of the function.
    truth: bool | None = None


@dataclass(frozen=True)
class Node:
    statement: ast.stmt
    edges: tuple[Edge, ...]
    predicate: ast.expr | None = None
    unsupported: str | None = None


@dataclass(frozen=True)
class Graph:
    entry: Span | None
    nodes: dict[Span, Node]
    unreachable: frozenset[Span]


def build_cfg(function: ast.FunctionDef | ast.AsyncFunctionDef) -> Graph:
    nodes = {}

    def block(body, successor):
        # Wire both arms to the same continuation, retaining disconnected tails.
        for statement in reversed(body):
            key = (
                statement.lineno,
                statement.col_offset,
                statement.end_lineno,
                statement.end_col_offset,
            )
            if isinstance(statement, ast.If):
                predicate = statement.test
                truth = True
                while isinstance(predicate, ast.UnaryOp) and isinstance(
                    predicate.op, ast.Not
                ):
                    predicate = predicate.operand
                    truth = not truth
                yes = block(statement.body, successor)
                no = block(statement.orelse, successor)
                nodes[key] = Node(
                    statement, (Edge(yes, truth), Edge(no, not truth)), predicate
                )
            elif isinstance(statement, (ast.Return, ast.Raise)):
                nodes[key] = Node(statement, ())
            else:
                reason = None
                if not isinstance(
                    statement, (ast.Expr, ast.Assign, ast.AnnAssign, ast.Pass)
                ):
                    reason = type(statement).__name__
                nodes[key] = Node(statement, (Edge(successor),), unsupported=reason)
            successor = key
        return successor

    entry = block(function.body, None)
    pending = [entry]
    seen = set()
    while pending:
        current = pending.pop()
        if current is not None and current not in seen:
            seen.add(current)
            pending.extend(edge.target for edge in nodes[current].edges)
    return Graph(entry, dict(sorted(nodes.items())), frozenset(nodes.keys() - seen))
