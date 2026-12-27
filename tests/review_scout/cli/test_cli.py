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
