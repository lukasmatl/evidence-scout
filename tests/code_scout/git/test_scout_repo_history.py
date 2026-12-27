import json
import subprocess

import pytest

from code_scout.commands.cli import RootFallbackApp


def test_history(tmp_path, capsys):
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

    def run(*args):
        RootFallbackApp()(
            ["repos", "history", "repo", "--workspace", str(tmp_path), *args]
        )
        return capsys.readouterr().out

    data = json.loads(run("--format", "json", "--path", "a", "--limit", "1"))
    assert data["truncated"] and data["source"] == "live-git"
    commit = data["commits"][0]
    assert commit["date"] and commit["subject"] == "merge"
    assert commit["changes"][0]["paths"] == ["a", "new"]
    assert "merge" in run("--range", "HEAD^..HEAD")
    for args in [
        ("--range", "missing..HEAD"),
        ("--path", "../x"),
        ("--path=-x",),
        ("--range=HEAD..-x",),
        ("--limit", "101"),
    ]:
        with pytest.raises(SystemExit) as error:
            run(*args)
        assert error.value.code == 2
    (root / ".git/shallow").write_text(commit["id"] + "\n")
    assert json.loads(run("--format", "json"))["shallow"]
