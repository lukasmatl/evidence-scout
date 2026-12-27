import json

import pytest

from code_scout.core.errors import CodeScoutError
from review_scout.commands.cli import main
from review_scout.commands.contracts import validate
from review_scout.planning.selection import Selection

from .test_baseline import repo as repo
from .test_baseline import stage_case


@pytest.mark.parametrize("command", ["plan", "review", "context"])
@pytest.mark.parametrize("race", [False, True])
def test_error(repo, capsys, monkeypatch, command, race):
    stage_case(repo, "T3")

    def changed(self, workspace):
        raise CodeScoutError("Selection changed")

    selector = ["--staged"] if race else ["--base", "missing"]
    args = [command, "--workspace", str(repo[0]), "--format", "json", *selector]
    if command == "context":
        bundle = "0" * 64
        if race:
            assert main(["plan", *args[1:]]) == 0
            bundle = json.loads(capsys.readouterr().out)["bundles"][0]["id"]
        args.extend(["--bundle", bundle, "--max-characters", "8000"])
    if race:
        monkeypatch.setattr(Selection, "recheck", changed)
    assert main(args) == 1
    output = capsys.readouterr()
    report = json.loads(output.out)
    validate(report["schema"], report)
    assert report["status"] == "incomplete"
    assert ("Selection changed" if race else "missing") in output.err
    assert output.err.strip() in report["limitations"]
    if command == "context":
        assert report["bundle_id"] == bundle
        assert report["budget"] == dict(
            used=0, units=0, max_characters=8000, max_units=10, per_file=3000
        )


@pytest.mark.parametrize("value", ["a" * 63, "A" * 64, "g" * 64, "0" * 65])
def test_bad_bundle(value, capsys):
    assert (
        main(["context", "--base", "missing", "--bundle", value, "--format", "json"])
        == 2
    )
    output = capsys.readouterr()
    assert not output.out
    assert "usage:" in output.err
