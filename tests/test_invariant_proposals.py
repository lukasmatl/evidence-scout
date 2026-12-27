"""Offline opt-in comparison using the verify adapter before answer synthesis."""

import json
from dataclasses import replace
from unittest.mock import Mock

from code_scout.engines.verify import (
    OpenAIModelTarget,
    RLMBoundary,
    RLMIsolation,
    RLMModelRoute,
    RLMRequest,
    RLMResponse,
    VerifyBudgets,
    VerifyEngine,
    _run_with_timeout,
)
from code_scout.evidence.pack import EvidencePack
from code_scout.invariant.mining import mine_candidates
from code_scout.invariant.report import report
from code_scout.invariant.schema import parse_rules
from code_scout.invariant.snapshot import load_snapshot
from code_scout.pipeline.scan import scan_workspace
from code_scout.workspace.config import create_workspace_config


def compare(workspace, snapshot, *, boundary: RLMBoundary | None = None):
    inventory = load_snapshot(workspace, snapshot, (".",))
    baseline = mine_candidates(inventory)

    def identity(document):
        (rule,) = parse_rules(dict(version=1, rules=[document]))
        return replace(
            rule,
            id="",
            requires=tuple(sorted(rule.requires, key=lambda c: (c.symbol, c.argument))),
        )

    seen = {identity(item["rule"]) for item in baseline}
    result = dict(
        discovered=len(seen), incremental=[], approvals=[], rejected=0, duplicates=0
    )
    if boundary is None:
        return result
    query = "Return JSON array of rule and ref pairs"
    pack = EvidencePack(
        query=query,
        evidence=(),
        relationships=(),
        repository_map=(),
        needs_review=(),
        context=json.dumps(
            dict(
                snapshot=snapshot,
                sources={
                    path: data.decode() for path, data in inventory.retained.items()
                },
            )
        ),
        truncated=False,
    )
    route = RLMModelRoute(OpenAIModelTarget("http://localhost/v1", "fake"), None)
    budgets = VerifyBudgets(
        max_iterations=1, max_sub_calls=1, timeout_seconds=1, max_output_characters=2000
    )
    request = RLMRequest(
        query, pack.render(), {}, route, route, RLMIsolation("local"), budgets
    )
    try:
        response = _run_with_timeout(boundary, request, budgets.timeout_seconds)
        VerifyEngine._enforce_budgets(response, budgets)
        items = json.loads(response.answer)
        if not isinstance(items, list):
            raise ValueError
    except (TimeoutError, ValueError) as exc:
        return dict(result, error=type(exc).__name__)
    for item in items:
        try:
            if (
                not isinstance(item, dict)
                or set(item) != {"rule", "ref"}
                or not isinstance(item["ref"], str)
                or item["ref"] not in inventory.retained
            ):
                raise ValueError
            key = identity(item["rule"])
        except ValueError:
            result["rejected"] += 1
            continue
        if key in seen:
            result["duplicates"] += 1
            continue
        records = json.loads(report(workspace, snapshot, (key,)))["records"]
        if not any(
            row["verdict"] == "supported" and row["evidence"][-1]["path"] == item["ref"]
            for row in records
        ):
            result["rejected"] += 1
            continue
        seen.add(key)
        result["incremental"].append(item["rule"]["id"])
    return result


def test_proposals(tmp_path):
    create_workspace_config(tmp_path)
    source = tmp_path / "a.py"
    source.write_text(
        "from api import save, valid\ndef f(x):\n"
        " if not valid(x): raise ValueError\n save(x)\n"
    )
    workspace = str(tmp_path)
    snapshot = scan_workspace(workspace, extractor="package_metadata").snapshot_id
    source.write_text("pass")
    before = {p: p.read_bytes() for p in tmp_path.rglob("*.json")}
    fake = Mock(spec=RLMBoundary)
    assert compare(workspace, snapshot)["discovered"] == 0
    fake.run.assert_not_called()
    rule = dict(
        id="new",
        scope=["."],
        sink=dict(symbol="api.save", argument=0),
        requires=[dict(symbol="api.valid", argument=0)],
    )
    proposal = dict(rule=rule, ref="a.py")
    fake.run.return_value = RLMResponse(
        answer=json.dumps(
            [
                proposal,
                dict(proposal, rule=dict(rule, id="alias")),
                dict(proposal, ref="missing"),
                dict(proposal, rule={}),
                dict(
                    proposal, rule=dict(rule, sink=dict(symbol="api.other", argument=0))
                ),
            ]
        )
    )
    assert compare(workspace, snapshot, boundary=fake) == dict(
        discovered=0, incremental=["new"], approvals=[], rejected=3, duplicates=1
    )
    assert "save(x)" in fake.run.call_args.args[0].external_context
    fake.run.return_value = RLMResponse(answer="{")
    assert compare(workspace, snapshot, boundary=fake)["error"] == "JSONDecodeError"
    fake.run.side_effect = TimeoutError
    assert compare(workspace, snapshot, boundary=fake)["error"] == "TimeoutError"
    assert fake.run.call_count == 3
    assert before == {p: p.read_bytes() for p in tmp_path.rglob("*.json")}
