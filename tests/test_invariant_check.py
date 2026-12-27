import json

from code_scout.commands.cli import app
from code_scout.pipeline.scan import scan_workspace
from code_scout.workspace.config import create_workspace_config


def test_check(tmp_path, capsys):
    create_workspace_config(tmp_path)
    source = tmp_path / "a.py"
    source.write_text(
        "from api import save, valid, safe\n"
        "def f(x):\n if not valid(x): raise ValueError\n"
        " if not safe(x): raise ValueError\n save(x)\n"
    )
    snapshot = scan_workspace(str(tmp_path), extractor="package_metadata").snapshot_id
    path = tmp_path / "rules.json"
    args = [
        "invariant",
        "check",
        "--workspace",
        str(tmp_path),
        "--snapshot",
        snapshot,
        "--rules",
        str(path),
    ]

    def run(symbol, code):
        path.write_text(
            json.dumps(
                dict(
                    version=1,
                    rules=[
                        dict(
                            id="r",
                            scope=["."],
                            sink=dict(symbol=symbol, argument=0),
                            requires=[
                                dict(symbol="api." + name, argument=0) for name in names
                            ],
                        )
                    ],
                )
            )
        )
        result = app(args + ["--format", "json"])
        out = capsys.readouterr()
        assert result == code, out
        return out.out.encode()

    names = ["valid", "safe"]
    raw = run("api.save", 0)
    source.write_text("!")
    names.reverse()
    assert run("api.save", 0) == raw
    assert app(args) == 0
    assert "supported" in capsys.readouterr().out
    run("api.other", 3)
    run("api.valid", 1)
    run("", 2)
