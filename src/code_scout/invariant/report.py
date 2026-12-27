"""Canonical check reports over retained inventories."""

import ast
import hashlib
import json
import platform
from dataclasses import asdict, replace

from code_scout.invariant.cfg import build_cfg
from code_scout.invariant.flow import check_guard
from code_scout.invariant.operations import operation_sites
from code_scout.invariant.schema import Rule
from code_scout.invariant.snapshot import load_snapshot
from code_scout.invariant.summary import investigate
from code_scout.storage.source_revisions import deterministic_source_revision_id


def canonical(value):
    return json.dumps(
        value, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ).encode()


def citation(inventory, path, span):
    if path not in inventory.analyzed or path not in inventory.retained:
        raise ValueError("Missing retained citation")
    revision, _ = inventory.analyzed[path]
    data = inventory.retained[path]
    digest = hashlib.sha256(data).hexdigest()
    lines = (
        data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    )
    start, left, end, right = span
    if (
        revision.path != path
        or digest != revision.content_sha256
        or revision.id
        != deterministic_source_revision_id(
            repository_id=revision.repository_id, path=path, content_sha256=digest
        )
        or not 1 <= start <= end <= len(lines)
        or not 0 <= left < len(lines[start - 1].encode())
        or not 0 < right <= len(lines[end - 1].encode())
        or (start == end and left >= right)
    ):
        raise ValueError("Invalid retained citation")
    return dict(
        repository_id=revision.repository_id,
        revision_id=revision.id,
        content_sha256=revision.content_sha256,
        path=path,
        start=start,
        end=end,
    )


def evaluate(inventory, site, requirement, requirements, cache, costs):
    if site.uncertainty or requirement.argument != 0:
        return "unknown", site.uncertainty or "unsupported predicate position", []
    tree = inventory.analyzed[site.path][1]
    matches = [
        fn
        for fn in ast.walk(tree)
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
        and any(
            arg is site.argument
            for call in ast.walk(fn)
            if isinstance(call, ast.Call)
            for arg in call.args
        )
    ]
    if len(matches) != 1:
        return "unknown", "unresolved caller", []
    function = matches[0]
    call = next(
        n
        for n in ast.walk(function)
        if isinstance(n, ast.Call) and site.argument in n.args
    )
    guards = {
        s.argument: req
        for req in requirements
        for s in operation_sites(inventory, Rule("", (".",), req, ()))
        if s.path == site.path and s.argument is not None
    }
    definitions = {}
    for node in ast.walk(function):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            candidates = [
                fn
                for fn in tree.body
                if isinstance(fn, ast.FunctionDef) and fn.name == node.func.id
            ]
            if candidates and not any(
                isinstance(binding, ast.Name)
                and isinstance(binding.ctx, ast.Store)
                and binding.id == node.func.id
                or isinstance(binding, ast.arg)
                and binding.arg == node.func.id
                for binding in ast.walk(tree)
            ):
                definitions[node] = candidates

    def resolve(node, index):
        result, cost = investigate(
            node,
            index,
            definitions,
            predicates,
            snapshot=inventory.snapshot_id,
            predicate=requirement,
            cache=cache,
        )
        costs.append(cost)
        return result

    predicates = {
        n
        for n in ast.walk(tree)
        if isinstance(n, ast.Call) and n.args and guards.get(n.args[0]) == requirement
    }
    result = check_guard(
        build_cfg(function),
        call,
        call.args.index(site.argument),
        predicates,
        resolve=lambda node, index: (
            resolve(node, index) if node is not call and node in definitions else None
        ),
        readonly={
            n
            for n in ast.walk(function)
            if isinstance(n, ast.Call) and n.args and n.args[0] in guards
        },
    )
    refs = [citation(inventory, site.path, span) for span in result.helpers] + [
        dict(citation(inventory, site.path, span), branch=truth)
        for span, truth in result.branches
    ]
    if result.status == "supported":
        return "supported", "guard established", refs
    if result.status == "bypass":
        return "bypass", "static path without guard", refs
    return "unknown", result.status, refs


def report(
    workspace: str, snapshot: str, rules: tuple[Rule, ...], *, matching=False
) -> bytes:
    normalized = sorted(
        (
            replace(
                r,
                scope=tuple(sorted(r.scope)),
                requires=tuple(
                    sorted(r.requires, key=lambda c: (c.symbol, c.argument))
                ),
            )
            for r in rules
        ),
        key=lambda r: r.id,
    )
    records = []
    summaries = []
    cache = {}
    for rule in normalized:
        costs = []
        inventory = load_snapshot(workspace, snapshot, rule.scope)
        counts = dict(supported=0, bypass=0, unknown=0)
        for site in operation_sites(inventory, rule):
            checks = []
            evidence = []
            for requirement in rule.requires:
                verdict, reason, refs = evaluate(
                    inventory, site, requirement, rule.requires, cache, costs
                )
                checks.append(
                    dict(
                        requirement=asdict(requirement), verdict=verdict, reason=reason
                    )
                )
                evidence.extend(refs)
            verdict = min(
                (c["verdict"] for c in checks),
                key=("bypass", "unknown", "supported").index,
            )
            counts[verdict] += 1
            evidence.append(citation(inventory, site.path, site.span))
            records.append(
                dict(
                    rule_id=rule.id,
                    snapshot_id=snapshot,
                    caller=site.caller,
                    **({"expression": site.expression} if matching else {}),
                    sink=site.span,
                    verdict=verdict,
                    reason=next(c["reason"] for c in checks if c["verdict"] == verdict),
                    requirements=checks,
                    evidence=evidence,
                )
            )
        summaries.append(
            dict(
                rule_id=rule.id,
                scope=rule.scope,
                counts=counts,
                total=sum(counts.values()),
                no_sites=not any(counts.values()),
                incomplete=not inventory.complete,
                sources={
                    path: rev.content_sha256
                    for path, (rev, _) in sorted(inventory.analyzed.items())
                },
                analyzed=sorted(inventory.analyzed),
                unavailable=sorted(inventory.unavailable),
                unparseable=sorted(inventory.unparseable),
                excluded=len(inventory.unavailable) + len(inventory.unparseable),
                expansions=sum(costs),
            )
        )
    return canonical(
        dict(
            schema="invariant-check/1",
            analyzer="1",
            python=platform.python_version(),
            snapshot_id=snapshot,
            rules_digest=hashlib.sha256(
                canonical(list(map(asdict, normalized)))
            ).hexdigest(),
            budgets=dict(depth=4, expansions=100),
            records=records,
            summaries=summaries,
        )
    )


def diff(workspace, baseline, snapshot, rules):
    before, after = [
        json.loads(report(workspace, identity, rules, matching=True))
        for identity in (baseline, snapshot)
    ]

    def index(data):
        groups = {}
        for record in data["records"]:
            key = (
                record["rule_id"],
                record["evidence"][-1]["path"],
                record["caller"],
                record.pop("expression"),
            )
            groups.setdefault(key, []).append(record)
        return groups

    old, new = index(before), index(after)
    matched = {
        key for key in old.keys() & new.keys() if len(old[key]) == len(new[key]) == 1
    }

    def unmatched(groups):
        return [
            r for key, records in groups.items() if key not in matched for r in records
        ]

    return canonical(
        dict(
            schema="invariant-diff/1",
            baseline=before,
            target=after,
            baseline_uncertainty=[
                s
                for s in before["summaries"]
                if s["incomplete"] or s["no_sites"] or s["counts"]["unknown"]
            ],
            added=unmatched(new),
            removed=unmatched(old),
            regressions=[
                dict(before=r, after=new[k][0])
                for k, (r,) in ((k, v) for k, v in old.items() if k in matched)
                if r["verdict"] == "supported" and new[k][0]["verdict"] == "bypass"
            ],
            new_unknowns=[
                r
                for k, rs in new.items()
                for r in rs
                if r["verdict"] == "unknown"
                and (k not in matched or old[k][0]["verdict"] != "unknown")
            ],
            lost_coverage=[
                dict(rule_id=a["rule_id"], path=p)
                for a, b in zip(before["summaries"], after["summaries"], strict=True)
                for p in sorted(set(a["analyzed"]) - set(b["analyzed"]))
            ],
        )
    )
