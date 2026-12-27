import subprocess

from code_scout.workspace.repo_walk import discover_repositories


def git(path, *args):
    subprocess.run(
        ["git", "-c", "user.name=Fixture", "-c", "user.email=test@example.org", *args],
        cwd=path,
        check=True,
    )


def test_walk(tmp_path):
    assert not discover_repositories(tmp_path).checkouts
    git(tmp_path, "init")
    git(tmp_path, "commit", "--allow-empty", "-m", "fixture")
    git(tmp_path, "init", "a b/project")
    git(tmp_path, "worktree", "add", "--detach", "other/project")
    (tmp_path / "alias").symlink_to(tmp_path / "other")
    (tmp_path / "broken").mkdir()
    (tmp_path / "broken/.git").write_text("gitdir: missing")
    result = discover_repositories(tmp_path)
    assert [item.path for item in result.checkouts] == [
        ".",
        "a b/project",
        "other/project",
    ]
    assert len({item.selector for item in result.checkouts}) == 3
    assert "invalid checkout: broken" in result.reasons
    assert len(discover_repositories(tmp_path, max_depth=0).checkouts) == 1
    assert "checkout limit" in discover_repositories(tmp_path, max_checkouts=1).reasons


def test_submodule(tmp_path):
    git(tmp_path, "init", "source")
    git(tmp_path / "source", "commit", "--allow-empty", "-m", "fixture")
    git(tmp_path, "init", "parent")
    git(
        tmp_path / "parent",
        "-c",
        "protocol.file.allow=always",
        "submodule",
        "add",
        str(tmp_path / "source"),
        "child",
    )
    assert [
        item.path for item in discover_repositories(tmp_path / "parent").checkouts
    ] == [".", "child"]
