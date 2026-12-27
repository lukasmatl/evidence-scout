import json
import subprocess

from code_scout.commands.cli import RootFallbackApp


def test_state(tmp_path, capsys):
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True)

    git("init", "repo")
    git(
        "-C",
        "repo",
        "remote",
        "add",
        "origin",
        "https://u:SECRET@example.org/a/b.git?t=SECRET",
    )
    git(
        "-C",
        "repo",
        "-c",
        "user.name=T",
        "-c",
        "user.email=t@example.org",
        "commit",
        "--allow-empty",
        "-m",
        "init",
    )
    git("-C", "repo", "worktree", "add", "--detach", "../linked")
    (tmp_path / "linked/a\nb").touch()
    cli = RootFallbackApp()

    def run(*args):
        cli(["repos", *args, "--workspace", str(tmp_path), "--format", "json"])
        captured = capsys.readouterr()
        assert "SECRET" not in captured.out + captured.err
        return json.loads(captured.out)

    rows = run("list", "--status")["checkouts"]
    assert len(rows) == 2
    for row in rows:
        state = row["status"]
        assert state == run("show", row["selector"])["status"]
        assert state["remote"] == {"host": "example.org", "project": "a/b"}
        assert state["untracked"] == int(row["path"] == "linked")
