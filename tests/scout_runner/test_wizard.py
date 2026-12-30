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
    draft = run('../bad\n.git\nsrc\n+\ntest\npytest "a b"\ntest\n')
    assert draft.editable == {"A": ("src",), "B": ("src",)}
    assert draft.criteria == {"A": (("test",),), "B": (("test",),)}
    assert draft.checks == {"test": ("pytest", "a b")}
    assert capsys.readouterr().out.count("All open stories: editable paths") == 4
    assert list(tmp_path.iterdir()) == [path]


def test_project_skills(tmp_path, monkeypatch):
    from scout_runner.project_skills import project_skills

    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    root = tmp_path / "project"
    root.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(root)
    names, destination = project_skills(alias)
    assert "architecture-review" in names
    assert destination == root.resolve() / ".agents/skills"
    assert not list(root.iterdir())
    assert project_skills(alias, install=True) == (names, destination)
    files = [destination / name / "SKILL.md" for name in names]
    contents = [path.read_text() for path in files]
    assert all(contents)
    assert project_skills(alias, install=True) == (names, destination)
    assert [path.read_text() for path in files] == contents
    files[0].write_text("edited")
    with pytest.raises(
        ValueError, match="skill-install-failed: Existing skill differs"
    ):
        project_skills(alias, install=True)
    assert files[0].read_text() == "edited"


def test_project_skill_diagnostics(tmp_path, monkeypatch):
    from ai_factory.equip import install_skills
    from scout_runner.project_skills import project_skills

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(
        install_skills,
        "install_skills",
        lambda options: ([{"code": "invalid", "message": "missing metadata"}], None),
    )
    with pytest.raises(ValueError, match="invalid: missing metadata"):
        project_skills(tmp_path)


def test_optional_skill_metadata(tmp_path, monkeypatch):
    from ai_factory.equip import install_skills
    from scout_runner.project_skills import project_skills

    monkeypatch.setenv("HOME", str(tmp_path))
    verify = install_skills.verify_assets

    def without_metadata():
        return {
            path: data
            for path, data in verify().items()
            if not path.endswith("/agents/openai.yaml")
        }

    monkeypatch.setattr(install_skills, "verify_assets", without_metadata)
    names, destination = project_skills(tmp_path, install=True)
    metadata = destination / names[0] / "agents/openai.yaml"
    assert not metadata.exists()
    metadata.parent.mkdir(exist_ok=True)
    metadata.write_text("local")
    project_skills(tmp_path, install=True)
    assert metadata.read_text() == "local"


@pytest.mark.parametrize("command", ["setup", "init"])
@pytest.mark.parametrize(
    "mode", ["install", "deny", "fail", "rescan", "eof", "interrupt", "unreadable"]
)
def test_missing_project(tmp_path, monkeypatch, capsys, command, mode):
    from scout_runner import project_skills

    root = tmp_path / "project"
    root.mkdir()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("PATH", str(tmp_path))
    exe = tmp_path / "codex"
    exe.touch()
    exe.chmod(0o755)
    (root / "prd.json").write_text(
        '{"name":"demo","userStories":[{"id":"A","title":"a",'
        '"description":"a","priority":1,"passes":false,"acceptanceCriteria":["x"]}]}'
    )
    directory = root / ".agents/skills"
    directory.mkdir(parents=True)
    local = directory / "local/SKILL.md"
    if mode != "install":
        global_file = tmp_path / ".agents/skills/global/SKILL.md"
        global_file.parent.mkdir(parents=True)
        global_file.touch()
    if mode == "fail":

        def fail(workspace, *, install=False):
            if install:
                raise OSError("disk full")
            return ("demo",), directory

        monkeypatch.setattr(project_skills, "project_skills", fail)
    if mode == "unreadable":
        local.parent.mkdir()
        local.touch()
        original = type(local).read_bytes
        monkeypatch.setattr(
            type(local),
            "read_bytes",
            lambda self: (
                original(self)
                if self != local
                else (_ for _ in ()).throw(PermissionError("blocked"))
            ),
        )
    answers = dict(
        install=["", "yes", "", "cancel"],
        deny=["", ""],
        fail=["", "yes", "cancel"],
        rescan=["rescan", "", "cancel"],
        eof=[None],
        interrupt=[None],
        unreadable=["cancel"],
    )[mode]
    script = iter(["prd.json", "", "7", *answers])

    class Terminal(io.StringIO):
        def isatty(self):
            return True

        def readline(self, *args):
            value = next(script)
            if value is None:
                if mode == "interrupt":
                    raise KeyboardInterrupt
                return ""
            if value == "rescan" and mode == "rescan":
                local.parent.mkdir()
                local.touch()
            return value + "\n"

    monkeypatch.setattr(sys, "stdin", Terminal())
    assert main([command, "--cwd", str(root)]) == 1
    output = capsys.readouterr().out
    assert str(directory) in output
    assert output.count("5. Install /") == (
        2 if mode == "fail" else 1
    )
    assert output.count("6. ") == int(mode in ("install", "rescan"))
    assert output.count("4. Maximum") == 1
    assert ("disk full" in output) == (mode == "fail")
    assert ("blocked" in output) == (mode == "unreadable")
    assert ("Global skills in" in output) == (mode != "install")
    assert not (root / ".evidence-scout").exists()
    assert bool(list(directory.iterdir())) == (
        mode in ("install", "rescan", "unreadable")
    )
