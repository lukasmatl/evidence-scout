import json

import pytest

from scout_runner.commands.cli import main


@pytest.mark.parametrize("command", ["plan", "run"])
@pytest.mark.parametrize("mode", ["human", "json", "open", "invalid"])
def test_without_policy(tmp_path, monkeypatch, capsys, command, mode):
    monkeypatch.chdir(tmp_path)
    story = dict(id="A", title="A", description="task", priority=1,
                 acceptanceCriteria=["check"], passes=mode != "open")
    if mode == "invalid":
        story["dependsOn"] = ["missing"]
    path = tmp_path / "prd.json"
    path.write_text(json.dumps(dict(name="plan", userStories=[story])))
    args = [command, "--prd", path.name]
    if mode in ("open", "invalid"):
        with pytest.raises(SystemExit) as error:
            main(args)
        assert error.value.code
        message = capsys.readouterr().err
        assert ("run --prd prd.json" if mode == "open" else "missing") in message
    elif mode == "json":
        assert main(args + ["--json"]) == 0
        result = json.loads(capsys.readouterr().out)
        assert (result["passed"], result["open"]) == (1, 0)
    else:
        assert main(args) == 0
        assert "1 passed, 0 open" in capsys.readouterr().out
    assert list(tmp_path.iterdir()) == [path]
