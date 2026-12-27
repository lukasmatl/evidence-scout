import json

from code_scout.commands.cli import RootFallbackApp
from code_scout.pipeline.scan import scan_workspace
from code_scout.workspace.config import create_workspace_config


def test_diff(tmp_path, capsys):
    create_workspace_config(tmp_path)
    rules = tmp_path / "rules.json"
    rules.write_text(
        json.dumps(
            dict(
                version=1,
                rules=[
                    dict(
                        id="r",
                        scope=["."],
                        sink=dict(symbol="api.save", argument=0),
                        requires=[dict(symbol="api.valid", argument=0)],
                    )
                ],
            )
        )
    )

    def scan(body):
        (tmp_path / "a.py").write_text("from api import save, valid\n" + body)
        return scan_workspace(str(tmp_path), extractor="package_metadata").snapshot_id

    dup = "def d(x):\n if x: save(x)\n else: save(x)\n"
    old = scan(
        "def f(x):\n if not valid(x): raise ValueError\n save(x)\n"
        + dup
        + "def gone(x): save(x)\n"
    )
    new = scan("\n\n\ndef f(x): save(x)\n" + dup + "def added(x): save(x)\n")
    args = [
        "invariant",
        "diff",
        "--workspace",
        str(tmp_path),
        "--rules",
        str(rules),
        "--from",
        old,
        "--to",
        new,
    ]
    cli = RootFallbackApp()
    assert cli(args + ["--format", "json"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert len(data["regressions"]) == 1
    assert len(data["added"]) == len(data["removed"]) == 3
    assert cli(args) == 1
    assert "regressions" in capsys.readouterr().out

    from code_scout.storage import open_storage

    args[-1] = scan("def f(x):\n if not valid(x): raise ValueError\n save(x)\n")
    (tmp_path / "lost.py").write_text("x=1")
    covered = scan("def f(x): save(x+1)")
    (tmp_path / "lost.py").write_text("x=2")
    missing = scan("def f(x): save(x)\n")
    with open_storage(tmp_path) as db:
        db.execute("DROP TRIGGER prevent_source_revision_deletion")
        db.execute(
            "DELETE FROM source_revisions WHERE path='lost.py' AND content_sha256=?",
            ("93188956c3adf4e6fbd1517046217e27229b7889d4bd6337e9464b664bad8172",),
        )
    args[-3] = missing

    assert cli(args + ["--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["baseline_uncertainty"]
    args[-3], args[-1] = covered, missing
    assert cli(args + ["--format", "json"]) == 1
    assert json.loads(capsys.readouterr().out)["lost_coverage"]
