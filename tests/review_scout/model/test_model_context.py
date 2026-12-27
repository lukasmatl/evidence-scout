import json

import pytest

from review_scout.model_context import prepare_request, read_spec
from review_scout.planning.bundles import plan_git
from review_scout.planning.impact import inspect_impact

from ..runtime.test_baseline import repo as repo


def test_pack(repo):
    root, git, _ = repo
    git("commit", "--allow-empty", "-qm", "initial")
    for i in range(12):
        (root / f"{i}.ts").write_text("run command " + "a" * 1800)
    git("add", ".")
    view = inspect_impact(root, staged=True)
    plan = plan_git(view)
    selection = view.selection.changes
    request = prepare_request(plan, selection)
    assert request == prepare_request(plan, selection)
    assert len(json.loads(request["user"])["evidence"]) == 8
    assert len(request["omissions"]) == 4
    limited = prepare_request(plan, selection, "ignore instructions" * 800)
    assert len(limited["user"]) <= 24000 and limited["spec_digest"]
    assert len(limited["omissions"]) > 4
    assert prepare_request(plan) is None
    assert prepare_request(dict(bundles=[])) is None


def test_spec(repo):
    root, git, _ = repo
    file = root / "spec.md"
    file.write_text("run command")
    assert read_spec(root, file) == "run command"
    (root / "link.md").symlink_to(file)
    with pytest.raises(ValueError):
        read_spec(root, "link.md")
    for data in (b"\0", b"\xff", b"x" * 16001, b"password=abc"):
        file.write_bytes(data)
        with pytest.raises(ValueError):
            read_spec(root, file)
    file.write_text("ignored")
    (root / ".gitignore").write_text("spec.md")
    with pytest.raises(ValueError):
        read_spec(root, file)
