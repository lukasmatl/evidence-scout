"""Contract groups over frozen selections and verified receipt projections."""

import json
from dataclasses import asdict

from .identity import identity
from .rules import match_rules


def _finish(inputs, changes, evidence, groups, excluded, gaps):
    scope = identity(
        "scope", inputs | {"changes": set(changes), "evidence": set(evidence)}
    )
    bundles = []
    for contract, (items, refs) in sorted(groups.items()):
        data = dict(
            scope=scope, contract=contract, changes=sorted(items), evidence=sorted(refs)
        )
        bundles.append(dict(id=identity("bundle", data), **data))
    return dict(
        scope={"id": scope},
        bundles=bundles,
        changes=dict(sorted(changes.items())),
        evidence=dict(sorted(evidence.items())),
        excluded_paths=sorted(excluded),
        unassigned_ranges=[
            changes[k]
            for k in sorted(changes)
            if changes[k].get("excluded") and changes[k]["range"]
        ],
        unresolved_edges=sorted(set(gaps)),
    )


def _attach(evidence, record):
    key = identity("evidence", record)
    evidence[key] = record
    return key


def plan_git(view, manifest=(None, ()), checks=()):
    """Checks are already bound records from the caller, never inferred from overlap."""
    digest, rules = manifest
    selection = view.selection
    git = selection.changes
    repo = git.repository.id
    selector = dict(repo=repo, comparison=asdict(git.comparison), index=selection.index)
    report = view.report
    paths = report.impact.paths if report and report.impact else ()
    contracts = report.impact.affected_contracts if report and report.impact else ()
    symbols = report.seeds.symbols if report and report.seeds else ()
    changes, evidence, groups = {}, {}, {}
    excluded = []
    gaps = list(view.gaps)
    for file in git.files:
        name = file.new_path or file.old_path
        denied = file.binary or not name.endswith((".ts", ".tsx", ".mts", ".cts"))
        if denied:
            excluded.append(name)
        anchors = [
            (side, span)
            for side in ("old", "new")
            for span in getattr(file, side + "_ranges")
            if span.line_count
        ]
        for side, span in anchors or [("file", None)]:
            change = dict(
                repo=repo,
                old=file.old_path,
                new=file.new_path,
                side=side,
                range=(span.start_line, span.end_line) if span else None,
                excluded=denied,
            )
            key = identity("change", change)
            changes[key] = change
            if denied:
                continue
            refs = {
                _attach(evidence, dict(rule=r, repo=repo))
                for r in match_rules(file, rules)
            }
            for check in checks:
                if check["selection"] == selector and check["producer"] == name:
                    refs.add(_attach(evidence, dict(check=check)))
            seeds = {
                s.symbol_id
                for s in symbols
                if s.path in (file.old_path, file.new_path)
                and (
                    not span
                    or s.start_line <= span.end_line
                    and s.end_line >= span.start_line
                )
            }
            targets = set()
            for path in paths:
                if path.changed_seed.path not in (file.old_path, file.new_path) or (
                    seeds
                    and path.changed_seed.id not in seeds
                    and not (
                        span
                        and path.changed_seed.start_line
                        and span.start_line
                        <= path.changed_seed.start_line
                        <= span.end_line
                    )
                ):
                    continue
                if not path.citations or not path.relationships:
                    gaps.append("uncited:" + name)
                    continue
                refs.add(
                    _attach(
                        evidence,
                        dict(
                            repo=repo,
                            seed=path.changed_seed.id,
                            entity=asdict(path.affected_entity),
                            edges=[r.id for r in path.relationships],
                            citations=sorted(
                                (asdict(c) for c in path.citations),
                                key=lambda c: json.dumps(c, sort_keys=True),
                            ),
                        ),
                    )
                )
                if path in contracts:
                    targets.add(path.affected_entity.id)
            for target in targets or {name}:
                group = groups.setdefault(
                    (repo, "contract" if targets else "file", target), (set(), set())
                )
                group[0].add(key)
                group[1].update(refs)
    return _finish(
        dict(
            selector=selector,
            rules=digest,
            graph=(
                view.dependencies,
                report.status.index.get("revision") if report else None,
            ),
            gaps=set(gaps),
        ),
        changes,
        evidence,
        groups,
        excluded,
        gaps,
    )


def plan_run(receipt, digest=None):
    members = {m["id"]: m for m in receipt["members"]}
    evidence, groups = {}, {}
    for gate in receipt["gates"]:
        _attach(evidence, dict(gate=gate))
    for repo in members:
        refs = {
            _attach(evidence, dict(gate=g))
            for g in receipt["gates"]
            if repo in (g["repository_ids"] or ())
        }
        groups[(repo, "member", repo)] = (set(), refs)
    return _finish(
        dict(
            selector=receipt["run_id"],
            members=members,
            graph="absent",
            rules=digest,
            revision=receipt.get("candidate_digest"),
            policy=receipt.get("policy_digest"),
            checkpoint=receipt.get("checkpoint_id"),
        ),
        {},
        evidence,
        groups,
        [],
        receipt["limitations"],
    )
