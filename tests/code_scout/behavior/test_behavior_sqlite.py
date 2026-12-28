"""Offline controls for disposable SQLite collection and native evidence."""

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from code_scout.verification.behavior import load_behavior
from code_scout.verification.behavior import sqlite as observer
from code_scout.verification.behavior.comparison import InvalidObservation

from .test_behavior_gate import FIXTURE, cli


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def fixture(operation="insert", id_=2):
    action = {"operation": operation, "id": id_}
    if operation != "delete":
        action["value"] = "new"
    return encode({"seed": [{"id": 1, "value": "old"}], "action": action})


@pytest.mark.parametrize(
    ("operation", "id_", "expected"),
    [
        ("insert", 2, [{"id": 1, "value": "old"}, {"id": 2, "value": "new"}]),
        ("update", 1, [{"id": 1, "value": "new"}]),
        ("delete", 1, []),
    ],
)
def test_repeatable_actions(operation, id_, expected, monkeypatch):
    raw = fixture(operation, id_)
    calls = []
    snapshot = observer._snapshot

    def record(connection):
        calls.append(connection)
        return snapshot(connection)

    monkeypatch.setattr(observer, "_snapshot", record)
    result = observer.observe_sqlite(fixture=raw)
    assert result.passed
    assert observer.observe_sqlite(fixture=raw) == result
    assert len(calls) == 8
    for before, after in zip(calls[::2], calls[1::2], strict=True):
        assert before is after
        with pytest.raises(sqlite3.ProgrammingError):
            before.execute("SELECT 1")
    assert len({id(connection) for connection in calls}) == 4
    document = json.loads(result.document)
    spec = json.loads(raw)
    assert document["schema_sha256"] == digest(observer._SCHEMA.encode())
    assert document["fixture_sha256"] == digest(raw)
    assert document["seed_sha256"] == digest(encode(spec["seed"]))
    assert document["action_sha256"] == digest(encode(spec["action"]))
    for key, entry in document["observations"].items():
        assert entry["sha256"] == digest(encode(entry["snapshot"]))
        table = entry["snapshot"]["items"]
        assert table["schema"] == {"id": "INTEGER", "value": "TEXT"}
        assert table["rows"] == (spec["seed"] if key.endswith("before") else expected)


@pytest.mark.parametrize("mode", ["skip", "rollback"])
def test_missing_effect(mode):
    result = observer.observe_sqlite(fixture=fixture(), target_mode=mode)
    assert not result.passed
    observed = json.loads(result.document)["observations"]
    assert observed["target_before"] == observed["target_after"]
    assert observed["legacy_before"] == observed["target_before"]
    assert observed["legacy_after"] != observed["target_after"]
    assert not observer.observe_sqlite(fixture=fixture("delete", 99)).passed


@pytest.mark.parametrize(
    "raw",
    [
        b'{"seed":[],"action":{"operation":"drop","id":1}}',
        b'{"seed":[],"action":{"operation":"delete","id":true}}',
        b'{"seed":[],"seed":[],"action":{"operation":"delete","id":1}}',
        b'{"seed":[{"id":1,"value":"a"},{"id":1,"value":"b"}],"action":{}}',
        b'{"seed":[],"action":{"operation":"delete","id":1,"sql":"DELETE"}}',
        b'{"seed":[],"action":{"operation":"insert","id":1}}',
        b'{"seed":[],"action":{"operation":"delete","id":9223372036854775808}}',
    ],
)
def test_invalid_fixture(raw):
    with pytest.raises(InvalidObservation):
        observer.observe_sqlite(fixture=raw)


def test_production_path_and_partial_capture(tmp_path, monkeypatch):
    production = tmp_path / "production.sqlite"
    with sqlite3.connect(production) as connection:
        connection.execute("CREATE TABLE untouched (id INTEGER)")
    original = production.read_bytes()
    spec = json.loads(fixture())
    for key in ("database", "path", "uri"):
        with pytest.raises(InvalidObservation):
            observer.observe_sqlite(fixture=encode({**spec, key: str(production)}))
    with pytest.raises(InvalidObservation):
        observer.observe_sqlite(fixture=fixture(), target_mode=str(production))
    assert production.read_bytes() == original
    with pytest.raises(InvalidObservation):
        observer.observe_sqlite(fixture=fixture(), max_json_bytes=300)
    with pytest.raises(InvalidObservation):
        observer.observe_sqlite(fixture=fixture("insert", 1))

    snapshot = observer._snapshot
    calls = []

    def interrupted(connection):
        calls.append(connection)
        if len(calls) == 4:
            raise KeyboardInterrupt
        return snapshot(connection)

    with monkeypatch.context() as patch:
        patch.setattr(observer, "_snapshot", interrupted)
        with pytest.raises(KeyboardInterrupt):
            observer.observe_sqlite(fixture=fixture())
    assert len(calls) == 4
    for connection in calls:
        with pytest.raises(sqlite3.ProgrammingError):
            connection.execute("SELECT 1")
    assert observer.observe_sqlite(fixture=fixture()).passed
    assert set(tmp_path.iterdir()) == {production}


def test_native_sqlite_mutation_gate(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    subprocess.run(["sh", str(FIXTURE / "bootstrap.sh"), str(workspace)], check=True)
    monkeypatch.setenv("PATH", f"{Path(sys.executable).parent}:{os.environ['PATH']}")
    raw = fixture()
    (workspace / "reviewed/request.json").write_bytes(raw)
    script = workspace / "reviewed/observer.py"
    script.write_text("""import hashlib, json
from pathlib import Path
from code_scout.verification.behavior.sqlite import observe_sqlite
fixture = Path("reviewed/request.json").read_bytes()
mode = Path("outputs/mode.txt").read_text()
result = observe_sqlite(fixture=fixture, target_mode=mode)
print(json.dumps({"observations": [{"scenario_id": "price",
    "fixture_sha256": hashlib.sha256(fixture).hexdigest(),
    "health": {"price-document": True}, "document": result.document.decode()}]}))
""")
    candidate = workspace / "outputs/price.json"
    mode_path = workspace / "outputs/mode.txt"
    policy = workspace / "behavior-verification.toml"
    policy.write_text(
        policy.read_text().replace(
            '"outputs/price.json"]', '"outputs/price.json", "outputs/mode.txt"]'
        )
    )

    def precollect(mode):
        result = observer.observe_sqlite(fixture=raw, target_mode=mode)
        mode_path.write_text(mode)
        candidate.write_bytes(result.document)
        return result

    healthy = precollect("commit")
    assert healthy.passed
    definition = load_behavior(workspace, profile="demo")
    manifest = tmp_path / "capture.json"
    manifest.write_text(
        json.dumps(
            {
                "source_revision": "a" * 40,
                "source_content_sha256": "b" * 64,
                "observer_sha256": digest(script.read_bytes()),
                "scenario_digest": definition.definition_digest,
                "observations": [
                    {
                        "scenario_id": "price",
                        "document": healthy.document.decode(),
                        "fixture_sha256": digest(raw),
                        "health": {"price-document": healthy.passed},
                    }
                ],
            }
        )
    )
    proposal = cli(
        workspace,
        "behavior",
        "capture",
        "--profile",
        "demo",
        "--manifest",
        str(manifest),
        "--output",
        str(tmp_path / "proposals"),
    )
    baseline = workspace / "reviewed/baseline.json"
    old_hash = digest(baseline.read_bytes())
    baseline.write_bytes(Path(proposal["path"]).read_bytes())
    behavior = workspace / "behavior.toml"
    behavior.write_text(behavior.read_text().replace(old_hash, proposal["sha256"]))
    session = cli(
        workspace,
        "change",
        "session",
        "begin",
        "--repo",
        "api=api",
        "--repo",
        "client=client",
        "--reference-repo",
        "schemas=schemas",
        "--policy",
        "behavior-verification.toml",
        "--profile",
        "demo",
    )["session_id"]
    change = cli(workspace, "change", "begin", "US-015", "--session", session)[
        "change_id"
    ]
    for member in ("api", "client"):
        state = workspace / member / "src/state.txt"
        state.write_text(state.read_text() + "contract=ready\n")
    for mode, expected in [
        ("commit", 0),
        ("skip", 1),
        ("rollback", 1),
        ("invalid", 2),
        ("commit", 0),
    ]:
        if expected == 2:
            mode_path.write_text(mode)
        else:
            assert precollect(mode).passed is (expected == 0)
        cli(workspace, "behavior", "compare", "--profile", "demo", expected=expected)
        run = cli(workspace, "change", "verify", change, expected=expected)
        assert [gate["exit_code"] for gate in run["gates"]] == [0, 0, 0, expected]
        gate = run["gates"][-1]
        assert gate["evidence_complete"] is (expected != 2)
        if expected == 2:
            assert gate["behavior_report"] is None
            continue
        diff = cli(workspace, "behavior", "diff", "--run", run["run_id"])
        report = diff["behavior_reports"][0]
        assert report["passed"] is (expected == 0)
        observation = report["observations"][0]
        assert observation["actual"]["sha256"] == digest(candidate.read_bytes())
        assert observation["fixture"]["sha256"] == digest(raw)
        artifact = gate["behavior_report"]
        data = (
            workspace
            / ".evidence-scout/code-scout/verification/runs"
            / run["run_id"]
            / artifact["name"]
        ).read_bytes()
        assert digest(data) == artifact["sha256"]
    assert candidate.read_bytes() == healthy.document
