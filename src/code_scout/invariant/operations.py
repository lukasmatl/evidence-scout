"""Index operation candidates using lexical bindings in retained trees."""

import ast
from dataclasses import dataclass
from pathlib import PurePosixPath

from code_scout.invariant.schema import Rule
from code_scout.invariant.snapshot import Inventory


@dataclass(frozen=True)
class Site:
    path: str
    revision_id: str
    caller: str
    span: tuple[int, int, int, int]
    argument: ast.expr | None
    uncertainty: str | None
    expression: str = ""


class Bindings(ast.NodeVisitor):
    def __init__(self, module, package):
        self.module = module
        self.package = package
        self.names = {}

    def add(self, name, target=None):
        self.names.setdefault(name, set()).add(target)

    def visit_Import(self, node):
        for item in node.names:
            root = item.name.split(".")[0]
            self.add(item.asname or root, item.name if item.asname else root)

    def visit_ImportFrom(self, node):
        parts = self.package.split(".")
        if node.level > len(parts):
            prefix = None
        else:
            base = parts[: len(parts) - node.level + 1] if node.level else []
            prefix = ".".join(base + ([node.module] if node.module else []))
        for item in node.names:
            self.add(
                item.asname or item.name, f"{prefix}.{item.name}" if prefix else None
            )

    def visit_FunctionDef(self, node):
        self.add(node.name, f"{self.module}.{node.name}")

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, node):
        self.add(node.name)

    def visit_Lambda(self, node):
        pass

    def visit_Name(self, node):
        if not isinstance(node.ctx, ast.Load):
            self.add(node.id)

    def visit_arg(self, node):
        self.add(node.arg)

    def visit_ExceptHandler(self, node):
        if node.name:
            self.add(node.name)
        self.generic_visit(node)


def resolve(func, scopes, symbol):
    suffix = ""
    while isinstance(func, ast.Attribute):
        suffix = "." + func.attr + suffix
        func = func.value
    if not isinstance(func, ast.Name):
        return "dynamic call"
    for scope in reversed(scopes):
        targets = scope.get(func.id)
        if "*" in scope:
            return "ambiguous import"
        if targets:
            if None in targets:
                return "shadowed or dynamic binding"
            if len(targets) > 1:
                return "ambiguous import"
            return None if next(iter(targets)) + suffix == symbol else "other"
    return (
        "unresolved binding" if suffix or func.id == symbol.split(".")[-1] else "other"
    )


def bound_calls(inventory: Inventory, scope):
    for path, (revision, tree) in sorted(inventory.analyzed.items()):
        file = PurePosixPath(path)
        if not any(
            root == "." or PurePosixPath(root) in file.parents for root in scope
        ):
            continue
        parts = list(file.with_suffix("").parts)
        if parts[-1] == "__init__":
            parts.pop()
            package = ".".join(parts)
        else:
            package = ".".join(parts[:-1])
        module = ".".join(parts)

        def walk(node, caller, scopes, package=package, path=path, revision=revision):
            if isinstance(
                node,
                (
                    ast.Module,
                    ast.FunctionDef,
                    ast.AsyncFunctionDef,
                    ast.ClassDef,
                    ast.Lambda,
                ),
            ):
                if not isinstance(node, ast.Module):
                    caller += "." + getattr(node, "name", "<lambda>")
                bindings = Bindings(caller, package)
                if hasattr(node, "args"):
                    bindings.visit(node.args)
                for child in ast.iter_child_nodes(node):
                    bindings.visit(child)
                scopes = [*scopes, bindings.names]
            if isinstance(node, ast.Call):
                yield path, revision, caller, node, scopes
            for child in ast.iter_child_nodes(node):
                yield from walk(child, caller, scopes)

        yield from walk(tree, module, [])


def operation_sites(inventory: Inventory, rule: Rule) -> list[Site]:
    sites = []
    symbol = rule.sink.symbol
    for path, revision, caller, node, scopes in bound_calls(inventory, rule.scope):
        reason = resolve(node.func, scopes, symbol)
        if reason != "other":
            argument = None
            if node.keywords or any(isinstance(a, ast.Starred) for a in node.args):
                reason = reason or "unsupported arguments"
            elif len(node.args) <= rule.sink.argument:
                reason = reason or "missing positional argument"
            elif not reason:
                argument = node.args[rule.sink.argument]
            sites.append(
                Site(
                    path,
                    revision.id,
                    caller,
                    (
                        node.lineno,
                        node.col_offset,
                        node.end_lineno,
                        node.end_col_offset,
                    ),
                    argument,
                    reason,
                    ast.dump(node),
                )
            )
    return sorted(sites, key=lambda site: (site.path, site.span))
