import hmac
import json
import stat

import pytest

from ai_factory.utils.scope import digest
from ai_factory.utils.serialization import encode

from ..cli.test_cli import run
from ..setup import test_init_publication
from ..setup.test_design import image

approved_fixture = test_init_publication.approved

KEY = "ef" * 32


@pytest.fixture
def setup_update(approved_fixture, monkeypatch):
    root, _, invoke = approved_fixture
    invoke()
    monkeypatch.setenv("FACTORY_FIXTURE_UPDATE_KEY", KEY)
    (root / "bundle.json").write_bytes(
        encode(
            dict(
                version=1,
                assessment="assessment.json",
                mapping="mapping.json",
                selection="selection.json",
            )
        )
    )
    args = ["--json", "--workspace", "center", "update"]

    def preview():
        before = image(root)
        result = json.loads(
            run(args + ["--plan", "--bundle", "bundle.json"], root).stdout
        )
        assert image(root) == before
        return result

    def apply(plan):
        raw = encode(plan)
        approval = dict(
            version=1,
            issuer="fixture-owner",
            operation="update apply",
            planSha256=digest(raw),
            bundle="bundle.json",
            expiresAt=2**53 - 1,
        )
        signature = hmac.digest(bytes.fromhex(KEY), encode(approval), "sha256").hex()
        (root / "update.json").write_bytes(raw)
        (root / "update-approval.json").write_bytes(
            encode(dict(approval, signature=signature))
        )
        return json.loads(
            run(
                args + ["--apply", "update.json", "--approval", "update-approval.json"],
                root,
            ).stdout
        )

    return root, preview, apply


def test_update_apply(setup_update):
    root, preview, apply = setup_update
    selection = root / "selection.json"
    selection.write_bytes(
        encode(
            dict(
                version=1,
                repositories=[
                    dict(
                        id="web",
                        exclude=["architecture"],
                        include=["integration"],
                        runbooks={
                            "integration": dict(
                                command="fixture-check",
                                timeoutSeconds=1,
                                prerequisites="Fixture inputs",
                                expected="Assertions pass",
                                cleanup="Dispose the fixture",
                            )
                        },
                    )
                ],
            )
        )
    )
    plan = preview()
    assert plan["exitCode"] == 0, plan
    owner = root / "center" / "owner.txt"
    owner.write_text("owner")
    for row in plan["plan"]["changes"]:
        path = root / "center" / row["path"]
        if row["before"]:
            assert digest(path.read_bytes()) == row["before"]["sha256"]
            assert stat.S_IMODE(path.stat().st_mode) == row["before"]["mode"]
        else:
            assert not path.exists()
    result = apply(plan)
    assert result["exitCode"] == 0, result
    for row in plan["plan"]["changes"]:
        path = root / "center" / row["path"]
        if row["after"]:
            assert digest(path.read_bytes()) == row["after"]["sha256"]
            assert stat.S_IMODE(path.stat().st_mode) == row["after"]["mode"]
        else:
            assert not path.exists()
    assert {row["path"] for row in result["writeSet"]} == {
        row["path"] for row in plan["plan"]["changes"]
    } | set(plan["plan"]["directories"])
    assert result["update"]["outcome"] == "applied"
    assert owner.read_text() == "owner"
    again = preview()
    assert again["exitCode"] == 0, again
    assert again["plan"]["changes"] == []
    assert apply(again)["update"]["outcome"] == "unchanged"


@pytest.mark.parametrize("deleted", [False, True])
def test_update_conflicts(setup_update, deleted):
    root, preview, apply = setup_update
    plan = preview()
    assert plan["exitCode"] == 0, plan
    path = root / "center" / "design.json"
    if deleted:
        path.unlink()
    else:
        path.write_text("customized")
    before = image(root / "center")
    assert preview()["exitCode"] == 2
    assert apply(plan)["exitCode"] == 2
    assert image(root / "center") == before


def test_stale_preview(setup_update):
    root, preview, apply = setup_update
    plan = preview()
    path = root / "bundle.json"
    path.write_bytes(path.read_bytes() + b"\n")
    before = image(root / "center")
    assert apply(plan)["exitCode"] == 3
    assert image(root / "center") == before


def test_baseline_preview_contract(setup_update):
    from ..cli.test_inspection import compare

    root, preview, _ = setup_update
    compare(preview(), "update-plan")
    compare(rollback_command(root, "missing", ["--plan"]), "rollback-missing-run")
    (root / "selection.json").write_bytes(
        encode(dict(version=1, repositories=[dict(id="web", exclude=["api"])]))
    )
    compare(preview(), "update-coverage-lost")
    (root / "bundle.json").unlink()
    compare(preview(), "update-missing-bundle")


def test_update_pending(setup_update, monkeypatch):
    root, preview, apply = setup_update
    selection = root / "selection.json"
    selection.write_bytes(
        encode(dict(version=1, repositories=[dict(id="web", include=["mobile"])]))
    )
    plan = preview()
    monkeypatch.setenv("FACTORY_FIXTURE_UPDATE_INTERRUPT", "after-journal")
    result = apply(plan)
    assert result["exitCode"] == 5
    assert result["writeSet"] == []
    journal = root / "center" / (".factory-update-" + result["update"]["runId"])
    assert (journal / "intent.json").exists()
    assert preview()["exitCode"] == 5
    status = json.loads(run(["--json", "--workspace", "center", "status"], root).stdout)
    assert status["exitCode"] == 5


def multi_selection(root):
    (root / "selection.json").write_bytes(
        encode(
            dict(
                version=1,
                repositories=[
                    dict(
                        id="web",
                        exclude=["architecture"],
                        include=["integration"],
                        runbooks={
                            "integration": dict(
                                command="fixture-check",
                                timeoutSeconds=1,
                                prerequisites="Fixture inputs",
                                expected="Assertions pass",
                                cleanup="Dispose the fixture",
                            )
                        },
                    )
                ],
            )
        )
    )


def rollback_command(root, target, args):
    return json.loads(
        run(["--json", "--workspace", "center", "rollback", target, *args], root).stdout
    )


@pytest.mark.parametrize("drift", [False, True])
def test_resume_and_rollback(setup_update, monkeypatch, drift):
    root, preview, apply = setup_update
    monkeypatch.setenv("FACTORY_FIXTURE_ROLLBACK_KEY", "ab" * 32)
    multi_selection(root)
    plan = preview()
    assert plan["exitCode"] == 0
    monkeypatch.setenv("FACTORY_FIXTURE_UPDATE_INTERRUPT", "between-writes")
    interrupted = apply(plan)
    assert interrupted["exitCode"] == 5
    assert len(interrupted["writeSet"]) >= 1
    target = interrupted["update"]["runId"]
    monkeypatch.delenv("FACTORY_FIXTURE_UPDATE_INTERRUPT")
    args = [
        "--json",
        "--workspace",
        "center",
        "update",
        "--resume",
        target,
        "--approval",
        "update-approval.json",
    ]
    if drift:
        path = root / "center" / plan["plan"]["changes"][0]["path"]
        original = path.read_bytes()
        path.write_text("owner edit during interruption")
        before = image(root / "center")
        held = json.loads(run(args, root).stdout)
        assert held["exitCode"] == 5, held
        assert held["writeSet"] == []
        assert image(root / "center") == before
        path.write_bytes(original)
    resumed = json.loads(run(args, root).stdout)
    assert resumed["exitCode"] == 0, resumed
    before = image(root / "center")
    repeated = json.loads(run(args, root).stdout)
    assert repeated["update"]["outcome"] == "unchanged"
    assert repeated["writeSet"] == []
    assert image(root / "center") == before
    if drift:
        (root / "center" / plan["plan"]["changes"][0]["path"]).write_text("owner edit")
        before = image(root / "center")
    reverse = rollback_command(root, target, ["--plan"])
    if drift:
        assert reverse["exitCode"] == 2, reverse
        assert image(root / "center") == before
        return
    assert reverse["exitCode"] == 0, reverse
    raw = encode(reverse)
    approval = dict(
        version=1,
        issuer="fixture-owner",
        operation="rollback apply",
        planSha256=digest(raw),
        target=target,
        expiresAt=2**53 - 1,
    )
    signature = hmac.digest(bytes.fromhex("ab" * 32), encode(approval), "sha256").hex()
    (root / "rollback.json").write_bytes(raw)
    (root / "rollback-approval.json").write_bytes(
        encode(dict(approval, signature=signature))
    )
    journal = root / "center" / (".factory-update-" + target)
    historical = image(journal)
    monkeypatch.setenv("FACTORY_FIXTURE_UPDATE_INTERRUPT", "between-writes")
    result = rollback_command(
        root,
        target,
        ["--apply", "rollback.json", "--approval", "rollback-approval.json"],
    )
    assert result["exitCode"] == 5, result
    monkeypatch.delenv("FACTORY_FIXTURE_UPDATE_INTERRUPT")
    result = rollback_command(
        root,
        target,
        ["--resume", approval["planSha256"], "--approval", "rollback-approval.json"],
    )
    assert result["exitCode"] == 0, result
    assert image(journal) == historical
    for row in plan["plan"]["changes"]:
        leaf = root / "center" / row["path"]
        if row["before"]:
            assert digest(leaf.read_bytes()) == row["before"]["sha256"]
            assert stat.S_IMODE(leaf.stat().st_mode) == row["before"]["mode"]
        else:
            assert not leaf.exists()
    repeat = rollback_command(
        root,
        target,
        ["--resume", approval["planSha256"], "--approval", "rollback-approval.json"],
    )
    assert repeat["exitCode"] == 0, repeat
    assert repeat["writeSet"] == []
    assert image(journal) == historical


def test_rollback_interrupted_update(setup_update, monkeypatch):
    root, preview, apply = setup_update
    monkeypatch.setenv("FACTORY_FIXTURE_ROLLBACK_KEY", "ab" * 32)
    multi_selection(root)
    plan = preview()
    monkeypatch.setenv("FACTORY_FIXTURE_UPDATE_INTERRUPT", "between-writes")
    interrupted = apply(plan)
    assert interrupted["exitCode"] == 5
    target = interrupted["update"]["runId"]
    monkeypatch.delenv("FACTORY_FIXTURE_UPDATE_INTERRUPT")
    reverse = rollback_command(root, target, ["--plan"])
    assert reverse["exitCode"] == 0, reverse
    assert not reverse["plan"]["history"]["complete"]
    assert 0 < len(reverse["plan"]["changes"]) < len(plan["plan"]["changes"])
    raw = encode(reverse)
    approval = dict(
        version=1,
        issuer="fixture-owner",
        operation="rollback apply",
        planSha256=digest(raw),
        target=target,
        expiresAt=2**53 - 1,
    )
    signature = hmac.digest(bytes.fromhex("ab" * 32), encode(approval), "sha256").hex()
    (root / "rollback.json").write_bytes(raw)
    (root / "rollback-approval.json").write_bytes(
        encode(dict(approval, signature=signature))
    )
    journal = root / "center" / (".factory-update-" + target)
    historical = image(journal)
    result = rollback_command(
        root,
        target,
        ["--apply", "rollback.json", "--approval", "rollback-approval.json"],
    )
    assert result["exitCode"] == 0, result
    assert image(journal) == historical
    for row in plan["plan"]["changes"]:
        leaf = root / "center" / row["path"]
        if row["before"]:
            assert digest(leaf.read_bytes()) == row["before"]["sha256"]
            assert stat.S_IMODE(leaf.stat().st_mode) == row["before"]["mode"]
        else:
            assert not leaf.exists()
    assert preview()["exitCode"] == 0
    repeat = rollback_command(
        root,
        target,
        ["--resume", approval["planSha256"], "--approval", "rollback-approval.json"],
    )
    assert repeat["exitCode"] == 0, repeat
    assert repeat["writeSet"] == []
