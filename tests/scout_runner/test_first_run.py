import sys

from scout_runner.commands import cli
from scout_runner.policy import read_policy


def test_first_run(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    skill = tmp_path / ".agents/skills/runner-story"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").touch()
    provider = tmp_path / "codex"
    provider.write_text("#!/bin/sh\nexit 99\n")
    provider.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    prd = tmp_path / "tasks/prd.json"
    prd.parent.mkdir()
    source = b"""{"name":"Demo","userStories":[{"id":"A","title":"Demo",
    "description":"Demo","priority":1,"passes":false,"acceptanceCriteria":["OK"]}]}"""
    prd.write_bytes(source)
    settings = tmp_path / ".ralph-tui/config.toml"
    settings.parent.mkdir()
    original = b'agent="codex"\nmaxIterations=2\n'
    settings.write_bytes(original)
    monkeypatch.setitem(sys.modules, "textual", None)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    answers = iter(["", "yes", "", "", "", "src", "+", "test", "pytest",
                    "test", "confirm", "no"])
    monkeypatch.setattr("builtins.input", lambda label: next(answers))
    args = ["--prd", "./tasks/prd.json"]
    assert cli.main(["run", *args]) == 0
    assert next(answers, None) is None
    policy = read_policy(tmp_path, ".evidence-scout/scout-runner/runner.toml")
    assert policy.policy.is_file()
    assert cli.main(["plan", *args]) == 0
    assert prd.read_bytes() == source
    assert settings.read_bytes() == original
