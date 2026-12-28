from pathlib import Path

import pytest
from test_policy import SAMPLE, pricing  # noqa: F401

from scout_core import config
from scout_runner.commands import cli


@pytest.mark.parametrize("command", ["plan", "run"])
def test_job_snapshot(command, tmp_path, pricing, monkeypatch):  # noqa: F811
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SCOUT_RUNNER_HOME", str(tmp_path))
    global_file = tmp_path / "config.toml"
    global_file.write_text("iterations=9")
    folder = tmp_path / ".evidence-scout/scout-runner/config.toml"
    folder.parent.mkdir(parents=True)
    folder.write_text("iterations=2\ntimeout_seconds=30")
    Path("runner.toml").write_text(SAMPLE.replace("timeout_seconds = 1200", ""))
    reads = dict.fromkeys([global_file, folder], 0)
    original = config._read_layer

    def track(path):
        data = original(path)
        if path in reads:
            reads[path] += 1
        if path == folder and reads[path] == 1:
            folder.write_text("iterations=5\ntimeout_seconds=60")
        return data

    monkeypatch.setattr(config, "_read_layer", track)
    resolve = cli.resolve_job
    observed = []

    def check(root, plan, policy, **options):
        job = resolve(root, plan, policy, **options)
        observed.append((job.timeout_seconds, job.iterations))
        return job

    monkeypatch.setattr(cli, "resolve_job", check)
    monkeypatch.setattr(cli, "dispatch", lambda *args, **kwargs: 0)
    for count, expected in enumerate([(30, 2), (60, 5)], 1):
        assert cli.main([command, "prd.json", "--config", "runner.toml", "--json"]) == 0
        assert observed.pop() == expected
        assert reads == {global_file: count, folder: count}


@pytest.mark.parametrize("command", ["plan", "run"])
def test_discovery(command, tmp_path, pricing, monkeypatch, capsys):  # noqa: F811
    monkeypatch.chdir(tmp_path)
    root = Path.cwd()
    prd = Path("prd.json")
    prd.write_text(prd.read_text().replace("true", "false"))
    monkeypatch.setattr(cli, "dispatch", lambda *args, **kwargs: 0)
    monkeypatch.setattr("builtins.input", lambda *args: pytest.fail("prompt"))
    args = [command, "--prd", "prd.json", "--json", "--agent", "codex"]
    if command == "run":
        args.append("--headless")
    legacy = Path("runner.toml")
    legacy.write_text(SAMPLE)
    saved = Path(".evidence-scout/scout-runner/runner.toml")
    saved.parent.mkdir(parents=True, exist_ok=True)
    assert cli.main(args) == 0
    saved.write_text("[")
    with pytest.raises(SystemExit):
        cli.main(args)
    assert cli.main(args + ["--config", "runner.toml"]) == 0
    saved.write_text(SAMPLE.replace("US-001", "US-999"))
    capsys.readouterr()
    with pytest.raises(SystemExit):
        cli.main(args)
    error = capsys.readouterr().err
    assert "US-001" in error and "setup --force --prd" in error
    saved.write_text(SAMPLE)
    legacy.write_text("[")
    assert cli.main(args) == 0
    sibling = root.parent / (root.name + "-other")
    sibling.mkdir()
    monkeypatch.chdir(sibling)
    with pytest.raises(SystemExit):
        cli.main([command, "--prd", str(root / "prd.json"), "--json"])
