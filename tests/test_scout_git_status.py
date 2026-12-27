import subprocess

from code_scout.workspace.git_status import GitStatus, read_git_status


def test_checkout(tmp_path):
    def git(*args, check=True):
        return subprocess.run(
            ["git", "-c", "user.name=Test", "-c", "user.email=t@example.org", *args],
            cwd=tmp_path,
            check=check,
            stdout=subprocess.PIPE,
        ).stdout.strip()

    def snapshot():
        index = tmp_path / ".git/index"
        return (
            index.read_bytes() if index.exists() else None,
            git("show-ref", "--head", check=False),
        )

    def status():
        before = snapshot()
        result = read_git_status(tmp_path)
        assert before == snapshot()
        return result

    git("init", "-b", "main")
    assert status() == GitStatus("main", None, None, None, None, 0, 0, 0, 0)
    source = tmp_path / "? old\nname"
    source.write_text("original\n")
    git("add", ".")
    git("commit", "-m", "initial")
    head = git("rev-parse", "HEAD").decode()
    git("switch", "--detach")
    assert status() == GitStatus(None, head, None, None, None, 0, 0, 0, 0)
    git("switch", "-c", "topic")
    git("mv", source.name, "new")
    (tmp_path / "new").write_text("edited")
    (tmp_path / "a\tb").touch()
    assert status() == GitStatus("topic", head, None, None, None, 1, 1, 0, 1)
    git("restore", "--staged", "--worktree", ".")
    source.write_text("topic")
    git("commit", "-am", "topic")
    git("switch", "main")
    source.write_text("main")
    git("commit", "-am", "main")
    git("branch", "--set-upstream-to=topic")
    assert git("merge", "topic", check=False)
    state = status()
    assert (state.upstream, state.ahead, state.behind, state.conflicts) == (
        "topic",
        1,
        1,
        1,
    )
