from dataclasses import asdict, replace

import pytest

from review_scout.planning.bundles import plan_git, plan_run
from review_scout.planning.impact import inspect_impact

from ..runtime.test_baseline import CASES, stage_case
from ..runtime.test_baseline import repo as repo


@pytest.mark.parametrize("case", CASES)
def test_join(repo, case):
    root, git, _ = repo
    *_, diagnostic = stage_case(repo, case)
    view = inspect_impact(root, staged=True)
    changes = view.selection.changes
    check = dict(
        selection=dict(
            repo=changes.repository.id,
            comparison=asdict(changes.comparison),
            index=view.selection.index,
        ),
        producer="pricing.ts",
        consumer="index.ts",
        expectation=diagnostic,
    )
    plan = plan_git(view, checks=[check])
    (bundle,) = plan["bundles"]
    assert plan["evidence"][bundle["evidence"][0]]["check"] == check
    assert not plan_git(view, checks=[dict(check, selection=None)])["evidence"]
    assert plan_git(view, ("changed", ()), [check])["bundles"] != plan["bundles"]
    moved = replace(changes, repository=replace(changes.repository, root="/other"))
    assert (
        plan_git(
            replace(view, selection=replace(view.selection, changes=moved)),
            checks=[check],
        )
        == plan
    )
    git("commit", "-qm", "candidate")
    base = inspect_impact(root, base_ref="HEAD~1")
    assert plan_git(base)["scope"] != plan_git(view)["scope"]


def test_members():
    members = [dict(id=r, content_digest="same") for r in ("a", "b")]
    gate = dict(id="test", repository_ids=["a", "b"], path="index.ts")
    receipt = dict(run_id="r", members=members, gates=[gate], limitations=[])
    plan = plan_run(receipt)
    a, b = plan["bundles"]
    assert a["id"] != b["id"]
    assert a["evidence"] == b["evidence"] != []
    assert plan == plan_run(dict(receipt, members=members[::-1]))
