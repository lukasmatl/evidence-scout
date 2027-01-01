import hmac
import json

import pytest

from ai_factory.utils.scope import digest
from ai_factory.utils.serialization import encode

from ..cli.test_cli import RAW, run
from ..cli.test_inspection import compare, inspect
from ..setup import test_init_publication
from ..setup.test_design import image
from .test_equip_plan import SITE_METADATA

approved_fixture = test_init_publication.approved

KEY = "ef" * 32


@pytest.fixture
def installed(approved_fixture, monkeypatch):
    root, _, invoke = approved_fixture
    invoke()
    center = root / "center"
    (center / "equip.site-ts.json").write_bytes(
        encode(
            dict(
                version=1,
                workspaceId="fixture",
                discovery="fixture-confirmed",
                tools={
                    name: dict(state="qualified", version="1.2.3")
                    for name in ("git", "node", "npm", "code-scout")
                },
            )
        )
    )
    scope = ["--json", "--workspace", "center", "equip"]
    envelope = json.loads(run(scope + ["plan", "--profile", "site-ts"], root).stdout)
    plan = envelope["plan"]
    key = "cd" * 32
    monkeypatch.setenv("FACTORY_FIXTURE_EQUIP_KEY", key)
    claims = dict(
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
    (root / "equip.json").write_bytes(encode(envelope))
    (root / "equip-approval.json").write_bytes(
        encode(
            dict(
                claims,
                signature=hmac.digest(
                    bytes.fromhex(key), encode(claims), "sha256"
                ).hex(),
            )
        )
    )
    result = run(
        scope + ["apply", "--plan", "equip.json", "--approval", "equip-approval.json"],
        root,
    )
    assert result.returncode == 0, result.stdout
    monkeypatch.setenv("FACTORY_FIXTURE_REMOVE_KEY", KEY)
    monkeypatch.setenv("FACTORY_FIXTURE_ROLLBACK_KEY", KEY)
    return root, plan


def command(root, operation, target, *args):
    return json.loads(
        run(["--json", "--workspace", "center", operation, target, *args], root).stdout
    )


def seal(root, preview, operation, target):
    raw = encode(preview)
    claims = dict(
        version=1,
        issuer="fixture-owner",
        operation=operation + " apply",
        planSha256=digest(raw),
        target=target,
        expiresAt=2**53 - 1,
    )
    (root / "maintenance.json").write_bytes(raw)
    (root / "maintenance-approval.json").write_bytes(
        encode(
            dict(
                claims,
                signature=hmac.digest(
                    bytes.fromhex(KEY), encode(claims), "sha256"
                ).hex(),
            )
        )
    )
    return ["--apply", "maintenance.json", "--approval", "maintenance-approval.json"]


def test_remove_and_restore(installed):
    root, equip = installed
    skill = "factory-story"
    center = root / "center"
    leaf = next(
        row["path"]
        for row in equip["proposedWrites"]
        if row["path"].endswith("/" + skill + "/SKILL.md")
    )
    owner = (center / leaf).parent / "user.md"
    owner.write_text("Owner notes")
    reference = center / "workflow.txt"
    reference.write_text(skill)
    assert (
        command(root, "remove", skill, "--plan")["diagnostics"][0]["code"]
        == "remove-in-use"
    )
    reference.unlink()
    before = image(center)
    preview = command(root, "remove", skill, "--plan")
    compare(preview, "remove-plan")
    baseline = json.loads(RAW["remove-plan"]["stdout"])["plan"]
    metadata = leaf.removesuffix("SKILL.md") + "skill.json"
    assert preview["plan"]["changes"] == baseline["changes"] + [
        dict(
            path=metadata,
            before=dict(
                type="file", mode=0o644, sha256=digest(SITE_METADATA[metadata])
            ),
            after=None,
        )
    ]
    assert preview["plan"]["history"] == baseline["history"]
    assert image(center) == before
    paths = {row["path"] for row in preview["plan"]["changes"]}
    assert paths == {
        row["path"]
        for row in equip["proposedWrites"]
        if row["path"].startswith(leaf.rsplit("/", 1)[0] + "/")
    }
    args = seal(root, preview, "remove", skill)
    result = command(root, "remove", skill, *args)
    assert result["exitCode"] == 0, result
    assert {row["path"] for row in result["writeSet"]} == paths
    assert owner.read_text() == "Owner notes"
    assert all(not (center / path).exists() for path in paths)
    assert command(root, "remove", skill, *args)["writeSet"] == []
    assert command(root, "remove", skill, "--plan")["plan"]["changes"] == []
    assert inspect(root, "doctor")["exitCode"] == 0
    target = result["update"]["runId"]
    reverse = command(root, "rollback", target, "--plan")
    assert reverse["exitCode"] == 0, reverse
    restored = command(
        root, "rollback", target, *seal(root, reverse, "rollback", target)
    )
    assert restored["exitCode"] == 0, restored
    for path in paths:
        assert digest((center / path).read_bytes()) == next(
            row["sha256"] for row in equip["proposedWrites"] if row["path"] == path
        )
    assert owner.read_text() == "Owner notes"


def test_remove_dirty(installed):
    root, _ = installed
    preview = command(root, "remove", "factory-story", "--plan")
    assert preview["exitCode"] == 0, preview
    path = root / "center" / preview["plan"]["changes"][0]["path"]
    path.write_text("customized")
    before = image(root / "center")
    result = command(
        root, "remove", "factory-story", *seal(root, preview, "remove", "factory-story")
    )
    assert result["exitCode"] == 2, result
    assert image(root / "center") == before


def test_interrupted_remove(installed, monkeypatch):
    root, _ = installed
    skill = "factory-story"
    preview = command(root, "remove", skill, "--plan")
    assert preview["exitCode"] == 0, preview
    args = seal(root, preview, "remove", skill)
    monkeypatch.setenv("FACTORY_FIXTURE_REMOVE_INTERRUPT", "after-write")
    result = command(root, "remove", skill, *args)
    assert result["exitCode"] == 5, result
    assert len(result["writeSet"]) == 1
    assert inspect(root, "doctor")["exitCode"] == 5
    monkeypatch.delenv("FACTORY_FIXTURE_REMOVE_INTERRUPT")
    resume = [
        "--resume",
        result["update"]["runId"],
        "--approval",
        "maintenance-approval.json",
    ]
    path = root / "center" / result["writeSet"][0]["path"]
    path.write_text("owner replacement")
    before = image(root / "center")
    assert command(root, "remove", skill, *resume)["exitCode"] == 5
    assert image(root / "center") == before
    path.unlink()
    assert command(root, "remove", skill, *resume)["exitCode"] == 0
    assert inspect(root, "doctor")["exitCode"] == 0
