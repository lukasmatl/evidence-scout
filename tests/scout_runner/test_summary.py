import json

import pytest

from scout_runner.stories import summarize_prd


@pytest.mark.parametrize("mode", ["mixed", "passed", "invalid"])
def test_summary(tmp_path, monkeypatch, mode):
    monkeypatch.chdir(tmp_path)
    rows = [
        dict(id=key, title=key, description="task", priority=1,
             acceptanceCriteria=["check"], passes=key == "A" or mode == "passed")
        for key in "ABC"
    ]
    rows[1]["dependsOn"] = ["missing" if mode == "invalid" else "C"]
    source = json.dumps(dict(name="plan", userStories=rows))
    path = tmp_path / "prd.json"
    path.write_text(source)
    if mode == "invalid":
        with pytest.raises(ValueError):
            summarize_prd(path)
    else:
        targets = [
            dict(id=key, title=key, criteria=[dict(index=0, text="check")])
            for key in ("BC" if mode == "mixed" else "")
        ]
        assert summarize_prd(path) == dict(
            total=3, passed=3-len(targets), open=len(targets), open_stories=targets
        )
    assert path.read_text() == source
    assert list(tmp_path.iterdir()) == [path]


def test_workspace_outputs(tmp_path, monkeypatch):
    from contextlib import nullcontext
    from types import SimpleNamespace
    from uuid import uuid4

    from scout_core.storage import run_directory
    from scout_runner.execution import reconcile
    from scout_runner.storage.report import local_report

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    run = uuid4()
    summary = dict(run_id=str(run), status="delivered", iterations=1,
                   iteration_gap=0, aggregate={"gate_failure_ids": ["private"]})
    journal = SimpleNamespace(snapshot=lambda: {"runs": [
        dict(status="delivered", final_receipt="{}")
    ]})
    monkeypatch.setattr(reconcile, "open_journal", lambda *_: nullcontext(journal))
    monkeypatch.setattr(reconcile, "read_plan", lambda _: None)
    for index in range(2):
        root = tmp_path / f"workspace{index}"
        cwd = tmp_path / f"cwd{index}"
        root.mkdir()
        cwd.mkdir()
        monkeypatch.chdir(cwd)
        source = json.dumps(dict(name=str(index), userStories=[]))
        inputs = (SimpleNamespace(stories=[]), None, None, [],
                  {"completion_receipt": {}}, source)
        monkeypatch.setattr(reconcile, "checked_inputs", lambda *_: inputs)
        local_report(run, summary, save=True, workspace=root)
        directory = run_directory(root, run, create=False)
        assert "private" not in (directory / "report.json").read_text()
        external = tmp_path / f"requested{index}.json"
        reconcile.export_plan(root, run, external)
        assert not (directory / "evidence.json").exists()
        reconcile.export_plan(root, run)
        assert external.read_bytes() == (directory / "evidence.json").read_bytes()
        assert json.loads(external.read_bytes()) == json.loads(source)
        assert not list(cwd.iterdir())
        assert not list(home.iterdir())
