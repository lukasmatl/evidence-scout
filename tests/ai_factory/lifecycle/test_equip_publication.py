import base64
import hmac
import json
import stat
import time
from pathlib import Path

import pytest

from ai_factory.commands.cli import main
from ai_factory.utils.scope import digest
from ai_factory.utils.serialization import encode

from .test_equip_plan import SITE_METADATA, with_metadata

KEY = "ab" * 32


@pytest.fixture
def approved(tmp_path, monkeypatch, capsys):
    root = tmp_path.resolve()
    center = root / "center"
    center.mkdir()
    (center / "workspace.json").write_bytes(
        encode(
            dict(
                version=1,
                workspaceId="fixture",
                repositories=[{"id": "web"}],
            )
        )
    )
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
    owner = center / "owner.txt"
    owner.write_bytes(b"Owner notes\n")
    owner.chmod(0o640)
    monkeypatch.setenv("FACTORY_FIXTURE_EQUIP_KEY", KEY)
    monkeypatch.setenv("FACTORY_FIXTURE_INIT_KEY", "cd" * 32)
    scope = ["--json", "--workspace", str(center), "equip"]
    assert main(scope + ["plan", "--profile", "site-ts"]) == 0
    envelope = json.loads(capsys.readouterr().out)
    plan = envelope["plan"]
    plan_file = root / "plan.json"
    plan_file.write_bytes(encode(envelope))
    approval_file = root / "approval.json"
    approval = dict(
        version=1,
        issuer="fixture-owner",
        reviewer="fixture-reviewer",
        operation="equip apply",
        planSha256=plan["sha256"],
        workspace=plan["workspace"],
        workspaceId=plan["workspaceId"],
        expiresAt=int(time.time()) + 600,
        writeSet=plan["proposedWrites"],
    )

    def seal():
        signature = hmac.digest(bytes.fromhex(KEY), encode(approval), "sha256").hex()
        approval_file.write_bytes(encode(dict(approval, signature=signature)))

    seal()

    def invoke(phase="apply", run_id=None):
        args = scope + [
            phase,
            "--plan",
            str(plan_file),
            "--approval",
            str(approval_file),
        ]
        if phase in ("recover", "reverse"):
            args += ["--run-id", run_id or plan["sha256"]]
        code = main(args)
        result = json.loads(capsys.readouterr().out)
        assert code == result["exitCode"]
        return result

    return center, plan, approval, seal, invoke


@pytest.mark.parametrize(
    "point", ["after-journal", "before-publish", "during-publish", "after-publish"]
)
def test_interrupted_recovery_repeat(approved, monkeypatch, point):
    center, plan, _, _, invoke = approved
    owner = center / "owner.txt"
    before = owner.stat()
    monkeypatch.setenv("FACTORY_FIXTURE_EQUIP_INTERRUPT", point)
    result = invoke()
    assert result["exitCode"] == 5
    assert result["equip"]["runId"] == plan["sha256"]
    monkeypatch.delenv("FACTORY_FIXTURE_EQUIP_INTERRUPT")
    assert invoke()["diagnostics"][0]["code"] == "equip-recovery-required"
    assert invoke("recover", "0" * 64)["exitCode"] == 3
    result = invoke("recover")
    assert result["exitCode"] == 0
    assert result["equip"]["dispatch"] is False
    assert result["equip"]["outcome"] == "equipped"
    assert result["equip"]["discovered"] == sorted(
        skill["id"] for skill in plan["closure"]["skills"]
    )
    baseline = json.loads(
        (Path(__file__).parents[1] / "fixtures/baseline/raw.json").read_text()
    )
    expected = json.loads(baseline["equip-recover"]["stdout"])
    assert result["equip"]["discovered"] == expected["equip"]["discovered"]
    assert [
        {k: v for k, v in row.items() if k != "mode"} for row in plan["proposedWrites"]
    ] == with_metadata(expected["writeSet"])
    images = json.loads(
        (Path(__file__).parents[1] / "fixtures/baseline/images.json").read_text()
    )["equip-recovered"]
    for name, raw in SITE_METADATA.items():
        images[name] = dict(bytes=base64.b64encode(raw).decode(), mode=0o644)
    for row in plan["directories"] + plan["proposedWrites"]:
        path = center / row["path"]
        assert stat.S_IMODE(path.stat().st_mode) == row["mode"]
        if row["action"] == "create":
            assert digest(path.read_bytes()) == row["sha256"]
            assert path.read_bytes() == base64.b64decode(images[row["path"]]["bytes"])
            assert row["mode"] == images[row["path"]]["mode"]
    repeat = invoke()
    assert repeat["exitCode"] == 0
    assert repeat["equip"]["outcome"] == "already-equipped"
    assert repeat["writeSet"] == []
    assert owner.read_bytes() == b"Owner notes\n"
    assert owner.stat().st_mtime_ns == before.st_mtime_ns
    assert owner.stat().st_mode == before.st_mode


def test_stale_approval_and_conflict(approved):
    center, plan, approval, seal, invoke = approved
    approval["writeSet"] = []
    seal()
    assert invoke()["exitCode"] == 2
    approval["writeSet"] = plan["proposedWrites"]
    seal()
    (center / "skills").mkdir()
    custom = center / "skills" / "custom.txt"
    custom.write_text("custom")
    assert invoke()["exitCode"] == 2
    assert custom.read_text() == "custom"


def test_recovery_holds_modified_file(approved, monkeypatch):
    center, _, _, _, invoke = approved
    monkeypatch.setenv("FACTORY_FIXTURE_EQUIP_INTERRUPT", "during-publish")
    result = invoke()
    assert result["exitCode"] == 5
    row = next(row for row in result["writeSet"] if row["action"] == "create")
    path = center / row["path"]
    path.write_text("custom")
    monkeypatch.delenv("FACTORY_FIXTURE_EQUIP_INTERRUPT")
    assert invoke("recover")["exitCode"] == 5
    assert path.read_text() == "custom"


def test_stale_workspace(approved):
    center, _, _, _, invoke = approved
    (center / "workspace.json").write_bytes(
        encode(
            dict(
                version=1,
                workspaceId="fixture",
                repositories=[{"id": "changed"}],
            )
        )
    )
    assert invoke()["exitCode"] == 3
    assert not (center / "skills").exists()


def test_expired_approval_and_mode_drift(approved):
    center, plan, approval, seal, invoke = approved
    approval["expiresAt"] = 0
    seal()
    assert invoke()["exitCode"] == 3
    assert not (center / "skills").exists()
    approval["expiresAt"] = int(time.time()) + 600
    seal()
    assert invoke()["exitCode"] == 0
    path = center / plan["proposedWrites"][0]["path"]
    path.chmod(0o600)
    assert invoke()["exitCode"] == 5
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def image(root):
    return {
        str(path.relative_to(root)): (
            stat.S_IMODE(path.stat().st_mode),
            path.read_bytes() if path.is_file() else None,
        )
        for path in root.rglob("*")
        if not path.relative_to(root).parts[0].startswith(".factory-")
    }


def authorize_reverse(plan, approval, seal):
    approval["operation"] = "equip reverse"
    approval["writeSet"] = [
        dict(row, action="delete") for row in plan["proposedWrites"]
    ]
    seal()


@pytest.mark.parametrize("point", [None, "before-reverse", "after-reverse"])
def test_reverse_and_repeat(approved, monkeypatch, point):
    center, plan, approval, seal, invoke = approved
    before = image(center)
    assert invoke()["exitCode"] == 0
    installed = image(center)
    assert installed != before
    assert invoke("reverse")["exitCode"] == 2
    authorize_reverse(plan, approval, seal)
    if point:
        monkeypatch.setenv("FACTORY_FIXTURE_EQUIP_INTERRUPT", point)
        assert invoke("reverse")["exitCode"] == 5
        assert image(center) == (installed if point == "before-reverse" else before)
        monkeypatch.delenv("FACTORY_FIXTURE_EQUIP_INTERRUPT")
    result = invoke("reverse")
    assert result["exitCode"] == 0
    assert result["equip"]["outcome"] == "reversed"
    assert result["equip"]["dispatch"] is False
    assert image(center) == before
    repeat = invoke("reverse")
    assert repeat["exitCode"] == 0
    assert repeat["equip"]["outcome"] == "already-reversed"
    assert repeat["writeSet"] == []
    assert image(center) == before


@pytest.mark.parametrize("drift", ["bytes", "mode", "extra", "replacement", "missing"])
def test_reverse_holds_tree_drift(approved, drift):
    center, plan, approval, seal, invoke = approved
    assert invoke()["exitCode"] == 0
    path = center / plan["proposedWrites"][0]["path"]
    if drift == "bytes":
        path.write_bytes(b"owner edit")
    elif drift == "mode":
        path.chmod(0o600)
    elif drift == "extra":
        (center / "skills" / "owner.txt").write_bytes(b"owner")
    elif drift == "replacement":
        other = path.with_name("replacement")
        other.write_bytes(path.read_bytes())
        other.chmod(stat.S_IMODE(path.stat().st_mode))
        other.replace(path)
    else:
        path.unlink()
    before = image(center)
    authorize_reverse(plan, approval, seal)
    result = invoke("reverse")
    assert result["exitCode"] == 5
    assert result["writeSet"] == []
    assert image(center) == before


def test_reverse_refuses_recreated_destination(approved):
    center, plan, approval, seal, invoke = approved
    assert invoke()["exitCode"] == 0
    authorize_reverse(plan, approval, seal)
    assert invoke("reverse")["exitCode"] == 0
    (center / "skills").mkdir()
    (center / "skills" / "owner.txt").write_bytes(b"owner")
    before = image(center)
    assert invoke("reverse")["exitCode"] == 5
    assert image(center) == before


def test_reverse_requires_completed_run(approved, monkeypatch):
    center, plan, approval, seal, invoke = approved
    monkeypatch.setenv("FACTORY_FIXTURE_EQUIP_INTERRUPT", "during-publish")
    assert invoke()["exitCode"] == 5
    monkeypatch.delenv("FACTORY_FIXTURE_EQUIP_INTERRUPT")
    before = image(center)
    authorize_reverse(plan, approval, seal)
    assert invoke("reverse", "0" * 64)["exitCode"] == 3
    assert invoke("reverse")["exitCode"] == 5
    assert image(center) == before


def test_reverse_interrupted_then_drifted(approved, monkeypatch):
    center, plan, approval, seal, invoke = approved
    assert invoke()["exitCode"] == 0
    authorize_reverse(plan, approval, seal)
    monkeypatch.setenv("FACTORY_FIXTURE_EQUIP_INTERRUPT", "before-reverse")
    assert invoke("reverse")["exitCode"] == 5
    monkeypatch.delenv("FACTORY_FIXTURE_EQUIP_INTERRUPT")
    path = center / plan["proposedWrites"][0]["path"]
    path.write_bytes(b"edited during interruption")
    path.chmod(0o600)
    before = image(center)
    assert invoke("reverse")["exitCode"] == 5
    assert image(center) == before


def test_repeat_equip_preserves_local_skill(approved):
    center, plan, _, _, invoke = approved
    assert invoke()["exitCode"] == 0
    skills = center / "skills"
    names = sorted(row["id"] for row in plan["closure"]["skills"])
    assert sorted(path.parent.name for path in skills.rglob("SKILL.md")) == names
    license_bytes = Path("src/ai_factory/assets/licenses/lstack-skill.txt").read_bytes()
    for entry in skills.rglob("SKILL.md"):
        assert entry.with_name("LICENSE.txt").read_bytes() == license_bytes
    entry = next(skills.rglob("SKILL.md"))
    entry.write_text("Owner customization")
    before = image(skills)
    invoke()
    assert image(skills) == before


@pytest.mark.parametrize("layout", ["project", "embedded", "standalone"])
def test_selected_application(tmp_path, monkeypatch, capsys, layout):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("FACTORY_FIXTURE_EQUIP_KEY", KEY)
    root = tmp_path / layout
    root.mkdir()
    folder = root if layout == "standalone" else root / ".factory"
    folder.mkdir(exist_ok=True)
    saved = folder / "skills.selection.json"
    saved.write_text('{"include":["factory-review"]}')
    unmanaged = root / ".agents/skills/local"
    if layout == "embedded":
        (folder / "governance").mkdir()
    unmanaged.mkdir(parents=True)
    (unmanaged / "notes").write_text("mine")
    args = ["equip", "--workspace", str(root), "--json"]

    def run(*extra):
        code = main(args + list(extra))
        result = json.loads(capsys.readouterr().out)
        assert code == 0, result["diagnostics"]
        return result

    envelope = run("plan", "--from-selection")
    plan = envelope["plan"]
    file = tmp_path / "plan.json"
    file.write_bytes(encode(envelope))
    approval = tmp_path / "approval.json"
    body = dict(
        version=1,
        issuer="fixture-owner",
        reviewer="owner",
        operation="equip apply",
        planSha256=plan["sha256"],
        workspace=plan["workspace"],
        workspaceId=plan["workspaceId"],
        expiresAt=int(time.time()) + 600,
        writeSet=plan["proposedWrites"],
    )
    approval.write_bytes(
        encode(
            dict(
                body,
                signature=hmac.digest(bytes.fromhex(KEY), encode(body), "sha256").hex(),
            )
        )
    )
    apply = ["apply", "--plan", str(file), "--approval", str(approval)]
    file.write_bytes(encode(dict(envelope, plan=dict(plan, proposedWrites=[]))))
    assert main(args + apply) == 2
    capsys.readouterr()
    file.write_bytes(encode(envelope))
    saved.write_text('{"include":["factory-review"],"exclude":["factory-story"]}')
    assert main(args + apply) != 0
    capsys.readouterr()
    saved.write_text('{"include":["factory-review"]}')
    run(*apply)
    for row in plan["proposedWrites"]:
        assert digest((root / row["path"]).read_bytes()) == row["sha256"]
    assert (unmanaged / "notes").read_text() == "mine"
