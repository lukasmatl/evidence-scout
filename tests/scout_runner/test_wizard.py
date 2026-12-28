import io
import sys

import pytest

from scout_runner.commands.cli import main
from scout_runner.wizard import select_prd


@pytest.mark.parametrize("answer", ["back\n", "cancel\n", "", None])
def test_cancel(tmp_path, monkeypatch, answer):
    class Terminal(io.StringIO):
        def isatty(self):
            return True

        def readline(self, *args):
            if answer is None:
                raise KeyboardInterrupt
            return super().readline(*args)

    monkeypatch.setattr(sys, "stdin", Terminal(answer))
    assert select_prd(tmp_path) is None
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("command", ["setup", "init"])
def test_selection(tmp_path, monkeypatch, capsys, command):
    monkeypatch.setenv("COLUMNS", "18")
    path = tmp_path / "tasks/prd.json"
    path.parent.mkdir()
    path.write_text(
        '{"name":"demo","userStories":[{"id":"A","title":"a",'
        '"description":"a","priority":1,"passes":false,"acceptanceCriteria":["x"]}]}'
    )
    stream = io.StringIO("missing\ntasks/prd.json\ncancel\n\n")
    monkeypatch.setattr(stream, "isatty", lambda: True)
    monkeypatch.setattr(sys, "stdin", stream)
    monkeypatch.setenv("PATH", str(tmp_path))
    assert main([command, "--cwd", str(tmp_path), "--prd", "other.json"]) == 1
    assert select_prd(tmp_path) == path.relative_to(tmp_path)
    output = capsys.readouterr().out
    assert "Try again" in output and "[other.json]" in output
    assert output.count("1 total, 0 passed, 1 open") == 2
    assert list(tmp_path.rglob("*")) == [path.parent, path]


def test_pipe(tmp_path, monkeypatch, capsys):
    stream = io.StringIO("cancel\n")
    monkeypatch.setattr(sys, "stdin", stream)
    assert main(["setup", "--cwd", str(tmp_path)]) == 1
    assert stream.tell() == 0
    assert "interactive terminal" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("config", "answers", "expected"),
    [
        ("", "\n-1\n\n\n", ("codex", 4, ("a",))),
        ("", "missing\ndsh\nback\n", None),
        ("", "\n\ncancel\n", None),
        ('agent="claude"\nmaxIterations=8', "yes\n\n\n\n", ("claude", 8, ("a",))),
        ('agent="claude"', "no\n\n\n\n", ("codex", 4, ("a",))),
        ('agent="claude"', "yes\ncodex\n0\n\n", ("codex", 0, ("a",))),
        ('agent="bad"', "back\n", None),
        ("[", "cancel\n", None),
    ],
)
def test_defaults(tmp_path, monkeypatch, config, answers, expected):
    from scout_runner.wizard import select_defaults

    monkeypatch.setenv("PATH", str(tmp_path))
    for name in ("codex", "claude"):
        executable = tmp_path / name
        executable.touch()
        executable.chmod(0o755)
    if config:
        path = tmp_path / ".ralph-tui/config.toml"
        path.parent.mkdir()
        path.write_text(config)
    if "cancel" not in answers:
        skill = tmp_path / ".agents/skills/a/SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.touch()
    stream = io.StringIO(answers)
    monkeypatch.setattr(stream, "isatty", lambda: True)
    monkeypatch.setattr(sys, "stdin", stream)
    assert select_defaults(tmp_path) == expected
    assert stream.read() == ""


def test_collect(tmp_path, monkeypatch, capsys):
    import json

    from scout_runner.wizard import collect_draft

    path = tmp_path / "prd.json"
    path.write_text(
        json.dumps(
            dict(
                name="demo",
                userStories=[
                    dict(
                        id=k,
                        title=k,
                        description=k,
                        priority=1,
                        passes=False,
                        acceptanceCriteria=["works"],
                    )
                    for k in "AB"
                ],
            )
        )
    )

    def run(answers):
        stream = io.StringIO(answers)
        monkeypatch.setattr(stream, "isatty", lambda: True)
        monkeypatch.setattr(sys, "stdin", stream)
        return collect_draft(tmp_path, path, ("codex", 4, ("fake",)))

    assert run("src\ncancel\n") is None
    draft = run('../bad\n.git\nsrc\nB\nyes\n\n\n+\ntest\npytest "a b"\ntest\nyes\n')
    assert draft.editable == {"A": ("src",), "B": ("src",)}
    assert draft.criteria == {"A": (("test",),), "B": (("test",),)}
    assert draft.checks == {"test": ("pytest", "a b")}
    assert "A criterion 1: works needs a check" in capsys.readouterr().out
    assert list(tmp_path.iterdir()) == [path]
