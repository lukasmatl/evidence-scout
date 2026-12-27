import subprocess

import pytest

from code_scout.workspace.git_log import read_git_log


def test_history(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()

    def git(*args):
        subprocess.run(
            ["git", "-c", "user.name=Test", "-c", "user.email=t@example.org", *args],
            cwd=root,
            check=True,
        )

    git("init", "-b", "main")
    for name in ("a", "b"):
        (root / name).write_text(name)
    git("add", ".")
    git("commit", "-m", "root")
    git("checkout", "-b", "side")
    git("mv", "a", "new")
    git("commit", "-m", "rename")
    git("checkout", "main")
    git("merge", "--no-ff", "side", "-m", "merge")
    report = read_git_log(root, paths=["a"])
    assert report["source"] == "live-git"
    assert len(report["commits"]) == 2
    assert report["commits"][0]["changes"] == [
        {"status": "R100", "paths": ["a", "new"]}
    ]
    assert read_git_log(root, paths=["*"])["commits"] == []
    assert read_git_log(root, limit=1)["truncated"]
    assert read_git_log(root, max_paths=1)["commits"][-1]["paths_truncated"]
    assert len(read_git_log(root, base="HEAD^")["commits"]) == 1
    for args in (
        dict(limit=101),
        dict(limit=0),
        dict(base="missing"),
        dict(tip="--help"),
        dict(paths=["../outside"]),
        dict(paths=["/tmp"]),
        dict(paths=["-x"]),
    ):
        with pytest.raises(ValueError):
            read_git_log(root, **args)
    (root / ".git/shallow").write_text(report["tip"] + "\n")
    result = read_git_log(root)
    assert result["shallow"] and result["commits"] == []
