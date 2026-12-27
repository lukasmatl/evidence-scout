import copy
import hmac
import time

import pytest

from ai_factory.initialization.init_plan import file_record, write_manifest
from ai_factory.lifecycle.setup_transaction import publish_init
from ai_factory.utils.scope import ScopeError, digest, path_binding
from ai_factory.utils.serialization import encode

KEY = "ab" * 32


@pytest.fixture
def transaction(tmp_path):
    root = tmp_path.resolve()
    info = root.stat()
    files = [file_record("docs/a", "approved"), file_record("docs/b", "second")]
    plan = dict(
        version=1,
        workspaceId="test",
        destination="center",
        workspace=dict(
            pathSha256=path_binding(root), directory=[info.st_dev, info.st_ino]
        ),
        inputs={"assessment": "bound"},
        files=files,
        git={"files": [], "directories": [".git"]},
        writeSet=write_manifest(files, [".git"]),
    )
    plan["sha256"] = digest(encode(plan))
    envelope = dict(schemaVersion=1, command="init plan", exitCode=0, plan=plan)
    approval = {
        k: plan[k]
        for k in ("workspace", "workspaceId", "destination", "inputs", "writeSet")
    }
    approval.update(
        version=1,
        issuer="fixture-owner",
        operation="init apply",
        planSha256=plan["sha256"],
        expiresAt=int(time.time()) + 600,
        documents=dict(assessment="a", mapping="m", design="d"),
    )
    sign(approval)
    return root, envelope, approval, KEY, copy.deepcopy(plan)


def sign(approval):
    approval.pop("signature", None)
    approval["signature"] = hmac.digest(
        bytes.fromhex(KEY), encode(approval), "sha256"
    ).hex()


def interrupt(point):
    def checkpoint(actual):
        if actual == point:
            raise RuntimeError("interrupted")

    return checkpoint


@pytest.mark.parametrize(
    "point",
    [
        "after-journal",
        "before-publish",
        "during-publish",
        "after-publish",
    ],
)
def test_interrupt_and_recover(transaction, point):
    root, _, _, _, plan = transaction
    with pytest.raises(RuntimeError, match="interrupted"):
        publish_init(*transaction, checkpoint=interrupt(point))
    with pytest.raises(ScopeError, match="Recover"):
        publish_init(*transaction)
    with pytest.raises(ScopeError, match="run ID"):
        publish_init(*transaction, run_id="wrong")
    expected = (
        "published"
        if point in ("after-journal", "before-publish")
        else "already-published"
    )
    assert publish_init(*transaction, run_id=plan["sha256"]) == expected
    file = root / "center/docs/a"
    before = file.stat()
    assert file.read_text() == "approved"
    assert publish_init(*transaction) == "already-published"
    assert file.stat().st_ino == before.st_ino
    assert file.stat().st_mtime_ns == before.st_mtime_ns


@pytest.mark.parametrize(
    "field,value",
    [
        ("operation", "equip apply"),
        ("workspace", {}),
        ("inputs", {}),
        ("writeSet", []),
        ("expiresAt", 0),
        ("destination", "other"),
    ],
)
def test_approval_claims(transaction, field, value):
    root, _, approval, _, _ = transaction
    approval[field] = value
    sign(approval)
    with pytest.raises(ScopeError):
        publish_init(*transaction)
    assert list(root.iterdir()) == []


def test_changed_plan_and_unknown_run(transaction):
    root, envelope, _, _, plan = transaction
    with pytest.raises(ScopeError, match="No journal"):
        publish_init(*transaction, run_id=plan["sha256"])
    envelope["plan"]["inputs"] = {}
    with pytest.raises(ScopeError):
        publish_init(*transaction)
    assert list(root.iterdir()) == []


def test_occupied_and_owner_edits(transaction):
    root, _, _, _, plan = transaction
    target = root / "center"
    target.mkdir()
    with pytest.raises(ScopeError, match="occupied"):
        publish_init(*transaction)
    target.rmdir()
    with pytest.raises(RuntimeError):
        publish_init(*transaction, checkpoint=interrupt("during-publish"))
    file = target / "docs/a"
    file.write_text("owner edit")
    with pytest.raises(ScopeError):
        publish_init(*transaction, run_id=plan["sha256"])
    assert file.read_text() == "owner edit"
    assert not (target / "docs/b").exists()


def test_completed_owner_edits(transaction):
    root, _, _, _, plan = transaction
    publish_init(*transaction)
    file = root / "center/docs/a"
    file.write_text("customized")
    with pytest.raises(ScopeError):
        publish_init(*transaction, run_id=plan["sha256"])
    assert file.read_text() == "customized"


def test_replaced_directory(transaction):
    root, _, _, _, plan = transaction
    with pytest.raises(RuntimeError):
        publish_init(*transaction, checkpoint=interrupt("during-publish"))
    (root / "center").rename(root / "old")
    (root / "center").mkdir(mode=0o700)
    with pytest.raises(ScopeError):
        publish_init(*transaction, run_id=plan["sha256"])
    assert list((root / "center").iterdir()) == []
    assert (root / "old/docs/a").read_text() == "approved"


def test_interrupted_link_receipt(transaction, monkeypatch):
    from ai_factory.lifecycle import setup_transaction

    record = setup_transaction._record

    def fail_receipt(directory, name, data):
        if name == "receipt-" + digest("docs/a"):
            raise RuntimeError("interrupted after link")
        record(directory, name, data)

    with monkeypatch.context() as patch:
        patch.setattr(setup_transaction, "_record", fail_receipt)
        with pytest.raises(RuntimeError, match="after link"):
            publish_init(*transaction)
    root, _, _, _, plan = transaction
    file = root / "center/docs/a"
    assert file.stat().st_nlink == 2
    assert publish_init(*transaction, run_id=plan["sha256"]) == "already-published"
    assert file.stat().st_nlink == 1
    assert file.read_text() == "approved"


def test_ambiguous_missing_leaf(transaction, monkeypatch):
    from ai_factory.lifecycle import setup_transaction

    def fail_link(*args, **kwargs):
        raise RuntimeError("interrupted before link")

    with monkeypatch.context() as patch:
        patch.setattr(setup_transaction.os, "link", fail_link)
        with pytest.raises(RuntimeError, match="before link"):
            publish_init(*transaction)
    root, _, _, _, plan = transaction
    with pytest.raises(ScopeError, match="missing"):
        publish_init(*transaction, run_id=plan["sha256"])
    assert not (root / "center/docs/a").exists()


def test_fresh_plan_mismatch(transaction):
    root, _, _, _, plan = transaction
    plan["inputs"] = {"assessment": "changed"}
    with pytest.raises(ScopeError, match="Refresh"):
        publish_init(*transaction)
    assert list(root.iterdir()) == []
