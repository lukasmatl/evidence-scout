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


@pytest.mark.parametrize("action", ["resume", "export"])
def test_bound_receipts(tmp_path, monkeypatch, action):
    from contextlib import nullcontext
    from hashlib import sha256
    from types import SimpleNamespace
    from uuid import uuid4
    from scout_runner.execution import reconcile as module

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    run_id = uuid4()
    path = tmp_path / "inputs"
    path.write_bytes(b"{}")
    digest = sha256(path.read_bytes()).hexdigest()
    plan = SimpleNamespace(source_hash=digest, stories=[])
    snapshot = dict(
        runs=[dict(workspace=str(tmp_path), id=str(run_id), input_hash=digest, config_hash=digest,
                   status="delivered", final_receipt="{}")],
        events=[dict(payload='{"verification_store":1}'),
                dict(operation_key="inputs", payload=json.dumps(dict(config=str(path), plan=str(path))))],
        stories=[dict(session_id="s", attempt_id="a", story_id="A",
                      input_hashes=json.dumps(dict(policy=digest)))],
        evidence=[dict(story_id="A", scout_run_id=value) for value in ("first", "second")],
    )
    monkeypatch.setattr(module, "parse_plan", lambda _: plan)
    monkeypatch.setattr(module, "select_range", lambda *_: plan)
    monkeypatch.setattr(module, "read_policy", lambda *a, **kw: None)
    monkeypatch.setattr("scout_runner.policy.choose", lambda *_: SimpleNamespace(policy=path))
    journal = SimpleNamespace(snapshot=lambda: snapshot)
    monkeypatch.setattr(module, "open_journal", lambda *_: nullcontext(journal))

    def session(**kwargs):
        if kwargs.get("verification_dir") is None:
            return dict(session=dict(id="s", frozen_policy_digest=digest), attempts=[dict(id="a")])
        assert str(run_id) in str(kwargs["verification_dir"])
        raise ValueError("missing bound session")

    monkeypatch.setattr(module, "show_session", session)
    with pytest.raises(ValueError, match="missing bound session"):
        if action == "export":
            module.export_plan(tmp_path, run_id, tmp_path / "out.json")
        else:
            snapshot["runs"][0].update(status="active", cancel_requested=False)
            snapshot["turns"] = []
            for event in snapshot["events"]:
                event["type"] = "inputs"
            snapshot["events"].extend([
                dict(type="verify.result", payload='{"run_id":"second","attempt_id":"a"}'),
                dict(type="finish.intent", operation_key="finish.second"),
            ])
            module.recover(tmp_path, journal, {}, True)


    from scout_runner.evidence import completion
    from scout_runner.storage.journal import verification_directory

    def inspect_run(**kwargs):
        assert kwargs["run_id"] == "second"
        if kwargs.get("verification_dir") is None:
            return dict(candidate_digest=digest, gates=[dict(id="g", outcome="FAIL")])
        assert str(run_id) in str(kwargs["verification_dir"])
        raise ValueError("missing bound receipt")

    monkeypatch.setattr(completion, "inspect_run", inspect_run)
    receipt = dict(snapshot["evidence"][-1], candidate_digest=digest, gate_ids='["g"]')
    with pytest.raises(ValueError, match="missing bound receipt"):
        completion.failed_checks(tmp_path, receipt, verification_directory(snapshot))
    snapshot["events"][0]["payload"] = "{}"
    assert completion.failed_checks(tmp_path, receipt, verification_directory(snapshot))[1]


@pytest.mark.parametrize("mode", ["required", "advisory"])
def test_missing_review(tmp_path, monkeypatch, mode):
    from contextlib import nullcontext
    from types import SimpleNamespace
    from uuid import uuid4

    from review_scout.commands.cli import parse
    from scout_runner.evidence import completion

    monkeypatch.setenv("HOME", str(tmp_path))
    runner = uuid4()
    events = []

    def invoke(argv, **kwargs):
        args = parse(argv[1:])
        assert args.runner_id == runner
        assert args.run_id == ["receipt"]
        raise FileNotFoundError

    def transition(key, kind, payload):
        events.append(json.loads(payload))
        return nullcontext()

    monkeypatch.setattr(completion.subprocess, "run", invoke)
    journal = SimpleNamespace(transition=transition)
    snapshot = {"runs": [{"id": str(runner)}], "events": []}
    with pytest.raises(ValueError, match="incomplete required review") if mode == "required" else nullcontext():
        completion.record_review(tmp_path, "receipt", journal, snapshot, tmp_path, mode)
    assert events[0]["complete"] is False
