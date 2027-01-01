import json
from datetime import UTC, datetime
from uuid import UUID

import pytest

from ai_factory.evaluation import storage
from ai_factory.evaluation.models import Execution, Identity, Probe, TargetResult


def test_private_runs(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    report = b' {"a":1}\r\n'
    identity = Identity("local", "skill", "project")
    probe = Probe("tool", "1", "2")
    attempts = [
        storage.Attempt(
            TargetResult(identity, probe, Execution("complete"), "pass"),
            "skills/a",
            "digest",
            report,
        ),
        storage.Attempt(
            TargetResult(identity, probe, Execution("failed"), "incomplete"),
            "skills/b",
            None,
        ),
    ]

    def publish(root):
        return storage.publish_run(
            root,
            attempts,
            started=datetime.now(UTC),
            configuration_digest="config",
            policy_version="1",
        )

    for name in ("one", "two"):
        root = tmp_path / name
        root.mkdir()
        for bad in ("../escape", "/tmp", "a" * 32):
            with pytest.raises(ValueError):
                storage.run_path(root, bad)
        run = publish(root)
        assert run == storage.run_path(root, run.name)
        assert {p.name for p in run.iterdir()} == {
            "manifest.json",
            "summary.json",
            "findings.json",
            "raw",
        }
        first, second = json.loads((run / "manifest.json").read_bytes())["targets"]
        target = str(UUID(first["targetId"]))
        assert (run / "raw" / target / "report.json").read_bytes() == report
        assert second["exitState"] == "failed"
        assert second["rawDigest"] is None
        for path in [run, *run.rglob("*")]:
            assert path.stat().st_mode & 0o777 == (0o700 if path.is_dir() else 0o600)
        with monkeypatch.context() as patch:
            patch.setattr(storage.os, "fchmod", lambda *_: pytest.fail("interrupt"))
            with pytest.raises(pytest.fail.Exception):
                publish(root)
        assert list(run.parent.iterdir()) == [run]
        assert (run.parent.parent / "index.json").is_file()


def test_redirect(tmp_path):
    (tmp_path / ".evidence-scout").symlink_to(tmp_path)
    with pytest.raises((ValueError, OSError)):
        storage.publish_run(
            tmp_path,
            [],
            started=datetime.now(UTC),
            configuration_digest="config",
            policy_version="1",
        )
    assert not (tmp_path / "factory").exists()


def test_history(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from uuid import uuid4

    monkeypatch.setenv("HOME", str(tmp_path))
    read = storage.read_run
    with pytest.raises(FileNotFoundError, match="No evaluation history"):
        read(tmp_path)
    assert not list(tmp_path.iterdir())

    def publish(state):
        result = TargetResult(
            Identity("local", "skill", "project"),
            Probe("tool", "1", "2"),
            Execution(state),
            "pass" if state == "complete" else "incomplete",
        )
        return storage.publish_run(
            tmp_path,
            [storage.Attempt(result, "a", None)],
            started=datetime.now(UTC),
            configuration_digest="config",
            policy_version="1",
        )

    with ThreadPoolExecutor(2) as pool:
        paths = list(pool.map(publish, ["complete", "complete"]))
    store = paths[0].parent.parent
    index = store / "index.json"
    assert set(json.loads(index.read_bytes())["runs"]) == {p.name for p in paths}
    (store / ".stage-interrupted").mkdir()
    with monkeypatch.context() as patch:
        patch.setattr(storage, "_history", lambda _: pytest.fail("interrupted"))
        with pytest.raises(pytest.fail.Exception):
            publish("failed")
    latest = read(tmp_path)
    assert (
        json.loads((latest / "summary.json").read_bytes())["targets"][0]["decision"]
        == "incomplete"
    )
    cancelled = publish("cancelled")
    assert read(tmp_path) == cancelled
    assert not json.loads((cancelled / "summary.json").read_bytes())["targets"][0][
        "installationAllowed"
    ]
    latest = publish("failed")
    index.write_text("{")
    assert read(tmp_path) == latest
    assert json.loads(index.read_bytes())["runs"][0] == latest.name
    assert read(tmp_path, paths[0].name) == paths[0]
    with pytest.raises(FileNotFoundError, match="Missing"):
        read(tmp_path, str(uuid4()))
    with pytest.raises(ValueError):
        read(tmp_path, "../escape")
    (latest / "manifest.json").write_text("{}")
    with pytest.raises(ValueError, match="Corrupt"):
        read(tmp_path)
