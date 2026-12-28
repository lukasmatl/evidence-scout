import json

import pytest

from review_scout.commands.cli import main

from ..runtime.test_baseline import repo as repo
from ..runtime.test_baseline import stage_case


def test_commands(repo, capsys):
    stage_case(repo, "T3")
    args = ["--workspace", str(repo[0]), "--staged", "--format", "json"]
    assert main(["plan", *args]) == 0
    bundle = json.loads(capsys.readouterr().out)["bundles"][0]["id"]
    assert main(["context", *args, "--bundle", bundle, "--max-characters", "8000"]) == 1
    assert json.loads(capsys.readouterr().out)["evidence"]
    assert main(["review", *args[:-2]]) == 0
    assert "observations" in capsys.readouterr().out
    assert (
        main(
            [
                "review",
                "--workspace",
                str(repo[0]),
                "--base",
                "missing",
                "--format",
                "json",
            ]
        )
        == 1
    )
    assert json.loads(capsys.readouterr().out)["status"] == "incomplete"


@pytest.mark.parametrize(
    "line",
    [
        "plan",
        "context --staged",
        "review --base a --base b",
        "plan --staged --staged",
        "plan --run-id a --run-id b",
        "review --base a --staged",
        "plan --staged --claims file",
        "review --staged --max-characters 4",
    ],
)
def test_invalid(line, capsys):
    assert main(line.split()) == 2
    assert capsys.readouterr().err


def test_archive(repo, tmp_path):
    import subprocess

    stage_case(repo, "T3")
    root = repo[0]

    def invoke(*args, workspace=root, code=0):
        result = subprocess.run(
            ["review-scout", *args, "--workspace", str(workspace), "--format", "json"],
            capture_output=True,
        )
        assert result.returncode == code, result.stderr
        return json.loads(result.stdout) if not code else None

    directory = root / ".evidence-scout/review-scout/reports"
    ordinary = invoke("review", "--staged")
    assert not directory.exists()
    saved = invoke("review", "--staged", "--save")
    key = saved.pop("report_id")
    assert saved == ordinary
    assert invoke("review", "--staged", "--save")["report_id"] == key
    opened = invoke("show", key)
    assert opened["historical"] and not opened["acceptance_evidence"]
    assert opened["observations"] == saved["observations"]
    assert opened["scope"] == saved["scope"]
    invoke("show", "../" + key, code=2)
    invoke("show", "0" * 64, code=2)
    path = directory / f"{key}.json"
    other = tmp_path / "other"
    copy = other / path.relative_to(root)
    copy.parent.mkdir(parents=True)
    copy.write_bytes(path.read_bytes())
    invoke("show", key, workspace=other, code=2)
    path.write_text("{}")
    invoke("show", key, code=2)
    path.write_text("{")
    invoke("show", key, code=2)
