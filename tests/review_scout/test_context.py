import pytest

from review_scout.commands.contracts import validate
from review_scout.planning.bundles import plan_git, plan_run
from review_scout.planning.context import context
from review_scout.planning.impact import inspect_impact

from .test_baseline import repo as repo


@pytest.mark.parametrize(
    "source,limit,used",
    [
        ("é\n", 2, 2),
        ("é\n", 1, 0),
        ("a" * 3001, 4000, 0),
        ("const password='abc'", 100, 0),
    ],
)
def test_ranges(repo, source, limit, used):
    root, git, _ = repo
    git("commit", "--allow-empty", "-qm", "initial")
    (root / "a.ts").write_text(source)
    git("add", ".")
    view = inspect_impact(root, staged=True)
    plan = plan_git(view)
    key = plan["bundles"][0]["id"]
    result = context(plan, key, view.selection.changes, limit)
    validate("review-context/1", result)
    assert result["budget"]["used"] == used
    assert len(result["omissions"]) == int(not used)
    if used:
        assert result["evidence"][0]["quote"] == source
    with pytest.raises(ValueError):
        context(plan_git(view, ("changed", ())), key)
    with pytest.raises(ValueError):
        context(plan, key, max_characters=0)


def test_missing():
    plan = plan_run(dict(members=[dict(id="r")], run_id="a", gates=[], limitations=[]))
    result = context(plan, plan["bundles"][0]["id"])
    assert result["status"] == "incomplete"
    assert "No retained source snapshot" in result["limitations"]
