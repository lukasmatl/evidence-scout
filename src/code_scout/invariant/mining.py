"""Rank retained guard conventions by independent caller."""

import ast
import hashlib
from dataclasses import asdict

from code_scout.invariant.operations import bound_calls, operation_sites, resolve
from code_scout.invariant.report import canonical, evaluate
from code_scout.invariant.schema import Call, Rule, parse_rules

_PRIORITY = ("bypass", "unknown", "supported")


def _pairs(inventory, scope):
    conditions = {
        child
        for _, tree in inventory.analyzed.values()
        for node in ast.walk(tree)
        if isinstance(node, ast.If)
        for child in ast.walk(node.test)
    }
    sinks = {}
    predicates = {}
    for path, _, _, node, scopes in bound_calls(inventory, scope):
        name = node.func
        suffix = ""
        while isinstance(name, ast.Attribute):
            suffix = "." + name.attr + suffix
            name = name.value
        if not isinstance(name, ast.Name):
            continue
        targets = next((s[name.id] for s in reversed(scopes) if name.id in s), ())
        for target in targets:
            if not target or resolve(node.func, scopes, target + suffix):
                continue
            symbol = target + suffix
            if node in conditions and node.args:
                predicates.setdefault(path, set()).add(Call(symbol, 0))
            if node.args:
                sinks.setdefault(path, set()).update(
                    Call(symbol, i) for i in range(len(node.args))
                )
    return sorted(
        {
            (sink, pred)
            for path in predicates
            for sink in sinks[path]
            for pred in predicates[path]
            if sink != pred
        },
        key=lambda pair: (pair[0].symbol, pair[0].argument, pair[1].symbol),
    )


def mine_candidates(inventory, scope=(".",)):
    scope = tuple(sorted(set(scope)))
    candidates = []
    cache = {}
    for sink, predicate in _pairs(inventory, scope):
        identity = canonical(["invariant/1", scope, asdict(sink), asdict(predicate)])
        rule = Rule(hashlib.sha256(identity).hexdigest(), scope, sink, (predicate,))
        document = dict(
            id=rule.id,
            scope=list(scope),
            sink=asdict(sink),
            requires=[asdict(predicate)],
        )
        try:
            parse_rules(dict(version=1, rules=[document]))
        except ValueError:
            continue  # Some Python filenames cannot form policy symbols.
        callers = {}
        for site in operation_sites(inventory, rule):
            verdict, _, _ = evaluate(
                inventory, site, predicate, rule.requires, cache, []
            )
            key = site.path, site.caller
            callers[key] = min(
                callers.get(key, "supported"), verdict, key=_PRIORITY.index
            )
        counts = {v: list(callers.values()).count(v) for v in _PRIORITY}
        if counts["supported"] >= 2 and counts["supported"] >= 4 * counts["bypass"]:
            candidates.append(
                dict(
                    rule=document,
                    counts=counts,
                    exceptions=[
                        dict(path=path, caller=caller)
                        for (path, caller), verdict in sorted(callers.items())
                        if verdict == "bypass"
                    ],
                    excluded=len(inventory.unavailable) + len(inventory.unparseable),
                )
            )
    return sorted(candidates, key=lambda item: -item["counts"]["supported"])
