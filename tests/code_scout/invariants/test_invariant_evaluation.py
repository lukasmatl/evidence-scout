import json

from code_scout.commands.cli import RootFallbackApp
from code_scout.pipeline.scan import scan_workspace
from code_scout.workspace.config import create_workspace_config


def test_evaluation(tmp_path, capsys):
    create_workspace_config(tmp_path)
    root = tmp_path / "src"
    root.mkdir()
    source = "from api import save, valid\n"
    for i in range(4):
        source += f"def f{i}(x):\n    if valid(x): save(x)\n"
    (root / "sample.py").write_text(source)
    baseline = scan_workspace(str(tmp_path), extractor="package_metadata").snapshot_id
    (root / "sample.py").write_text(source + "def bypass(x): save(x)\n")
    snapshot = scan_workspace(str(tmp_path), extractor="package_metadata").snapshot_id
    app = RootFallbackApp()
    common = ["--workspace", str(tmp_path), "--format", "json"]
    selection = ["--snapshot", snapshot]
    assert app(["invariant", "discover", "--scope", "src"] + selection + common) == 0
    (candidate,) = json.loads(capsys.readouterr().out)["candidates"]
    assert candidate["counts"] == dict(supported=4, unknown=0, bypass=1)
    rules = tmp_path / "rules.json"
    rules.write_text(json.dumps(dict(version=1, rules=[candidate["rule"]])))
    for command, args in [
        ("check", selection),
        ("diff", ["--from", baseline, "--to", snapshot]),
    ]:
        assert app(["invariant", command, "--rules", str(rules)] + args + common) == 1
        assert json.loads(capsys.readouterr().out)


def test_deadline(tmp_path, monkeypatch):
    from unittest.mock import MagicMock, patch

    monkeypatch.syspath_prepend("scripts")
    import measure_invariant as harness

    process = MagicMock(pid=42)
    process.__enter__.return_value = process
    process.communicate.side_effect = harness.subprocess.TimeoutExpired("init", 10)
    with (
        patch.object(harness.shutil, "copytree"),
        patch.object(harness.time, "monotonic", side_effect=[0, 80, 90]),
        patch.object(harness.subprocess, "Popen", return_value=process) as launch,
        patch.object(harness.os, "killpg") as kill,
    ):
        assert harness.measure() == dict(status="incomplete", phase="init", elapsed=90)
        launch.assert_called_once()
        assert launch.call_args.kwargs["start_new_session"]
        process.communicate.assert_called_once_with(timeout=10)
        kill.assert_called_once_with(42, harness.signal.SIGKILL)
        process.wait.assert_called_once_with()
