import hmac
import json
from pathlib import Path

import pytest

from ai_factory.utils.serialization import encode

from ..setup.test_design import image
from ..setup.test_init_publication import approved  # noqa: F401
from .test_cli import run

BASELINE = json.loads(
    (Path(__file__).parents[1] / "fixtures/baseline/normalized.json").read_text()
)


def inspect(root, command="status"):
    args = ["--json", "--workspace", "center", command]
    if command == "doctor":
        args += ["--offline"]
    before = image(root)
    result = run(args, root)
    output = json.loads(result.stdout)
    assert result.returncode == output["exitCode"]
    assert output["writeSet"] == []
    assert image(root) == before
    return output


def compare(result, name):
    contract = BASELINE[name]
    assert sorted(result) == contract["keys"]
    assert result["exitCode"] == contract["exit"]
    assert result["status"] == contract["status"]
    assert [row["code"] for row in result["diagnostics"]] == contract["diagnostics"]


@pytest.mark.parametrize("point", ["after-journal", "during-publish", "after-publish"])
def test_pending_init(approved, monkeypatch, point):  # noqa: F811
    root, _, invoke = approved
    monkeypatch.setenv("FACTORY_FIXTURE_INIT_INTERRUPT", point)
    invoke(code=5)
    compare(inspect(root), "init-pending-status")
    assert inspect(root, "doctor")["exitCode"] == 5


def test_status_and_doctor(approved, monkeypatch):  # noqa: F811
    root, _, invoke = approved
    invoke()
    compare(inspect(root, "doctor"), "doctor-clean")
    center = root / "center"
    inventory = dict(
        version=1,
        workspaceId="fixture",
        discovery="fixture-confirmed",
        tools={
            name: dict(state="qualified", version="1.2.3")
            for name in ("git", "node", "npm", "code-scout")
        },
    )
    (center / "equip.site-ts.json").write_bytes(encode(inventory))
    scope = ["--json", "--workspace", "center", "equip"]
    envelope = json.loads(run(scope + ["plan", "--profile", "site-ts"], root).stdout)
    plan = envelope["plan"]
    key = "cd" * 32
    monkeypatch.setenv("FACTORY_FIXTURE_EQUIP_KEY", key)
    approval = dict(
        version=1,
        issuer="fixture-owner",
        reviewer="fixture-reviewer",
        operation="equip apply",
        planSha256=plan["sha256"],
        workspace=plan["workspace"],
        workspaceId=plan["workspaceId"],
        expiresAt=2**53 - 1,
        writeSet=plan["proposedWrites"],
    )
    signature = hmac.digest(bytes.fromhex(key), encode(approval), "sha256").hex()
    (root / "equip-plan.json").write_bytes(encode(envelope))
    (root / "equip-approval.json").write_bytes(
        encode(dict(approval, signature=signature))
    )
    args = ["--plan", "equip-plan.json", "--approval", "equip-approval.json"]
    monkeypatch.setenv("FACTORY_FIXTURE_EQUIP_INTERRUPT", "after-journal")
    assert run(scope + ["apply"] + args, root).returncode == 5
    compare(inspect(root), "equip-pending-status")
    monkeypatch.delenv("FACTORY_FIXTURE_EQUIP_INTERRUPT")
    assert (
        run(scope + ["recover", "--run-id", plan["sha256"]] + args, root).returncode
        == 0
    )
    compare(inspect(root), "status-clean")
    (center / "FACTORY.md").write_text("owner customization")
    compare(inspect(root), "status-customized")
    (center / "FACTORY.md").unlink()
    result = inspect(root)
    assert any(
        row["code"] == "missing-status-prerequisite" for row in result["diagnostics"]
    )
    assert result["inspection"]["drift"][0]["path"] == "FACTORY.md"
    (center / "ownership.json").write_text("{}")
    assert inspect(root)["exitCode"] == 2
    inventory["tools"]["git"] = {"state": "missing"}
    (center / "equip.site-ts.json").write_bytes(encode(inventory))
    assert "equip-tool-unqualified" in [
        row["code"] for row in inspect(root)["diagnostics"]
    ]


def test_unknown_journal(approved):  # noqa: F811
    root, _, invoke = approved
    invoke()
    journal = root / "center" / (".factory-equip-" + "0" * 64)
    journal.mkdir(mode=0o700)
    for command in ("status", "doctor"):
        result = inspect(root, command)
        assert result["exitCode"] == 5
        assert "status-invalid-journal" in [
            row["code"] for row in result["diagnostics"]
        ]


def test_verification_pending_and_invalid_evidence(approved):  # noqa: F811
    from ai_factory.utils.scope import digest

    root, _, invoke = approved
    invoke()
    center = root / "center"
    state = root / (".factory-freeze-" + digest(str(center)))
    state.mkdir(mode=0o700)
    run_id = "12345678-1234-1234-1234-123456789abc"
    attempt = state / ("verify-" + run_id + "-" + run_id)
    attempt.mkdir(mode=0o700)
    result = inspect(root, "doctor")
    assert result["exitCode"] == 5
    assert result["inspection"]["operations"][-1] == dict(
        operation="verify", runId=run_id, state="unfinished"
    )
    (attempt / "evidence.json").write_text("{}")
    result = inspect(root, "doctor")
    assert result["exitCode"] == 5
    assert "status-invalid-verify-state" in [
        row["code"] for row in result["diagnostics"]
    ]
