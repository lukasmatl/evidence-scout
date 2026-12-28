import json
from pathlib import Path

import pytest

from scout_runner.coverage import bind_coverage, selected_profile
from scout_runner.policy import read_policy
from scout_runner.setup import SetupDraft, render_policy, render_verification
from scout_runner.stories import read_plan


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    skill = tmp_path / '.agents/skills/a "skill"'
    skill.mkdir(parents=True)
    (skill / "SKILL.md").touch()
    (tmp_path / "my repo").mkdir()
    return tmp_path


@pytest.fixture
def bindings(workspace):
    path = workspace / "prd.json"
    rows = [
        dict(
            id=k,
            title=k,
            description="task",
            priority=1,
            acceptanceCriteria=["one", "two"],
            passes=k == "C",
        )
        for k in "ABC"
    ]
    path.write_text(json.dumps(dict(name="plan", userStories=rows)))
    return dict(
        plan=read_plan(path),
        checks={"test": ("never-run",)},
        criteria={k: (("test",), ("test",)) for k in "AB"},
    )


def test_render(workspace: Path, bindings) -> None:
    paths = ('my repo/a "file"',)
    draft = SetupDraft(
        workspace,
        "dsh",
        4,
        "my repo",
        ('a "skill"',),
        {"B": paths, "A": paths, "C": paths},
        **bindings,
    )
    config = Path(".evidence-scout/scout-runner/runner.toml")
    (workspace / config).parent.mkdir(parents=True)
    (workspace / config).write_text(render_policy(draft))
    policy = read_policy(workspace, config)
    assert policy.policy == workspace / config.with_name("verification.toml")
    policy.policy.write_text(render_verification(draft))
    bound = bind_coverage(draft.plan, policy, selected_profile(policy))
    assert [(b.story_id, b.ordinal, b.gates) for b in bound] == [
        (k, i, ("test",)) for k in "AB" for i in range(2)
    ]
    assert policy.skills == draft.skills
    assert policy.iterations == 4
    assert len(policy.stories) == 2
    for _, scope in policy.stories:
        assert scope.editable == (workspace / paths[0],)
        assert scope.providers == ("dsh",)


@pytest.mark.parametrize(
    "changes,error",
    [
        ({"checks": {"test": ()}}, "command"),
        ({"criteria": {"A": (("bad",), ("test",))}}, "Unknown"),
        ({"criteria": {"A": (("test",), ())}}, "unmapped"),
        ({"criteria": {}}, "unmapped"),
        ({"provider": "other"}, "provider"),
        ({"skills": ("missing",)}, "Missing or unreadable project skill missing"),
        ({"skills": ("../escape",)}, "Invalid skill"),
        ({"skills": ('a "skill"',) * 2}, "distinct"),
        ({"editable": {"A": ("src", "./src")}}, "overlaps"),
        ({"editable": {"A": ("../escape",)}}, "traversal"),
        ({"editable": {"A": (".evidence-scout/state",)}}, "Reserved"),
        ({"editable": {"A": (".git/config",)}}, "Reserved"),
    ],
)
def test_invalid(workspace: Path, changes: dict, error: str, bindings) -> None:
    answers = dict(
        **bindings, provider="claude", skills=('a "skill"',), editable={"A": ("src",)}
    )
    answers.update(changes)
    with pytest.raises(ValueError, match=error):
        render_policy(SetupDraft(workspace, iterations=2, repository=".", **answers))


def test_review(workspace, bindings, monkeypatch):
    from scout_runner import wizard

    draft = SetupDraft(
        workspace,
        "dsh",
        4,
        ".",
        ('a "skill"',),
        dict.fromkeys("AB", ("src",)),
        **bindings,
    )
    monkeypatch.setattr(wizard, "collect_draft", lambda *args: draft)
    answers = iter(["cancel", "confirm", "cancel", "confirm", "confirm"])
    monkeypatch.setattr(wizard, "prompt", lambda *args: next(answers))

    def save(force=False):
        return wizard.review(workspace, Path("prd.json"), (), force)

    folder = workspace / ".evidence-scout/scout-runner"
    assert not save()
    assert not folder.exists()
    assert save()
    first = folder / "runner.toml"
    first.write_text("old")
    with pytest.raises(ValueError):
        save()
    assert not save(True)
    assert first.read_text() == "old"
    replace = Path.replace

    def fail(path, target):
        if path.name == "verification.toml":
            raise OSError("injected")
        return replace(path, target)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", fail)
        with pytest.raises(OSError, match="injected"):
            save(True)
    assert first.read_text() == "old"
    assert save(True)
    assert first.read_text() == render_policy(draft)
    first.unlink()
    first.symlink_to(workspace / "prd.json")
    with pytest.raises(ValueError):
        save(True)
