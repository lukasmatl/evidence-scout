import json

from code_scout.commands.cli import RootFallbackApp
from code_scout.invariant.schema import parse_rules
from code_scout.pipeline.scan import scan_workspace
from code_scout.workspace.config import create_workspace_config


def test_discover(tmp_path, capsys):
    create_workspace_config(tmp_path)
    root = tmp_path / "src"
    root.mkdir()
    source = """from api import save, valid, publish
def check(x):
    if not valid(x): raise ValueError
def bad(x):
    save()
    save(x)
def uncertain(x):
    save()
"""
    for i in range(4):
        source += f"""def caller{i}(x):
    check(x)
    if x: save(x)
    else: save(x)
def publisher{i}(x):
    check(x)
    publish(x)
"""
    (root / "a.py").write_text(source)
    snapshot = scan_workspace(str(tmp_path), extractor="package_metadata").snapshot_id
    args = [
        "invariant",
        "discover",
        "--workspace",
        str(tmp_path),
        "--snapshot",
        snapshot,
        "--scope",
        "src",
    ]
    app = RootFallbackApp()
    assert app(args + ["--format", "json"]) == 0
    items = json.loads(capsys.readouterr().out)["candidates"]
    rules = parse_rules(dict(version=1, rules=[i["rule"] for i in items]))
    assert [r.sink.symbol for r in rules] == ["api.publish", "api.save"]
    assert items[1]["counts"] == dict(supported=4, bypass=1, unknown=1)
    assert len(items[1]["exceptions"]) == 1
    assert app(args) == 0
    assert "api.valid" in capsys.readouterr().out


def test_invariant_entry_points(capsys, monkeypatch):
    from code_scout.commands.cli import invariant_main

    assert RootFallbackApp()(["invariant", "--help"]) == 0
    assert "code-scout invariant COMMAND" in capsys.readouterr().out
    for command in ("discover", "check", "diff"):
        monkeypatch.setattr("sys.argv", ["invariant-scout", command, "--help"])
        assert invariant_main() == 0
        assert f"invariant-scout {command}" in capsys.readouterr().out
