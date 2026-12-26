import json
from pathlib import Path, PurePosixPath

import pytest

from ai_factory.equip import equip_plan
from ai_factory.resources.asset_store import AssetError
from ai_factory.utils.scope import digest, identity, path_binding
from ai_factory.utils.serialization import encode

RAW = json.loads((Path(__file__).parent / "fixtures/baseline/raw.json").read_text())


@pytest.fixture
def center(tmp_path):
    root = tmp_path.resolve()
    workspace = {
        "version": 1,
        "workspaceId": "fixture",
        "repositories": [{"id": "web"}],
    }
    (root / "workspace.json").write_bytes(encode(workspace))
    return root


def plan(root, profile="site-ts"):
    return equip_plan.plan_equip({"workspace": str(root), "profile": profile})


def snapshot(root):
    return {
        str(p.relative_to(root)): (
            p.read_bytes(),
            p.stat().st_mode,
            p.stat().st_mtime_ns,
        )
        for p in root.rglob("*")
        if p.is_file()
    }


@pytest.mark.parametrize("configured", [True, False])
def test_baseline(center, configured):
    if configured:
        (center / "equip.site-ts.json").write_bytes(
            encode(
                dict(
                    version=1,
                    workspaceId="fixture",
                    discovery="fixture-confirmed",
                    tools={
                        key: dict(state="qualified", version="1.2.3")
                        for key in ("git", "node", "npm", "code-scout")
                    },
                )
            )
        )
    before = snapshot(center)
    diagnostics, actual = plan(center)
    fixture = "equip-plan" if configured else "equip-missing-inventory"
    expected = json.loads(RAW[fixture]["stdout"])
    assert diagnostics == expected["diagnostics"]
    target = expected["plan"]
    target["closure"]["catalogSha256"] = (
        "32f166496e554282af24e5bf5b6e374648f621741ec35e8c6913c0b891c75e29"
    )
    target["workspace"] = dict(
        pathSha256=path_binding(center), directory=list(identity(center.stat()))
    )
    target["workspaceSha256"] = digest(
        encode(json.loads((center / "workspace.json").read_bytes()))
    )
    for row in target["proposedWrites"]:
        row["mode"] = 0o644
    target["directories"] = [
        dict(path=path, action="mkdir", mode=0o700 if path == "skills" else 0o755)
        for path in sorted(
            {
                str(parent)
                for row in target["proposedWrites"]
                for parent in PurePosixPath(row["path"]).parents
                if str(parent) != "."
            }
        )
    ]
    del target["sha256"]
    target["sha256"] = digest(encode(target))
    assert actual == target
    assert snapshot(center) == before


def test_invalid_profile_and_stale_pin(center, monkeypatch):
    before = snapshot(center)
    diagnostics, result = plan(center, "missing")
    assert result is None
    assert diagnostics[0]["code"] == "unsupported-equip-profile"

    def stale():
        raise AssetError("asset-digest-mismatch", "assets/profiles/site-ts.json")

    monkeypatch.setattr(equip_plan, "verify_assets", stale)
    diagnostics, result = plan(center)
    assert result is None
    assert diagnostics[0]["code"] == "equip-profile-pin-mismatch"
    assert snapshot(center) == before


def test_customized_skill_and_tool_states(center):
    skill = center / "skills/factory-story"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("Owner customization")
    (center / "equip.site-ts.json").write_bytes(
        encode(
            dict(
                version=1,
                workspaceId="fixture",
                discovery="fixture-confirmed",
                tools={
                    "git": {"state": "qualified", "version": "2.0"},
                    "node": {"state": "missing"},
                    "npm": {"state": "unverified"},
                },
            )
        )
    )
    before = snapshot(center)
    diagnostics, result = plan(center)
    assert result["conflicts"] == [{"tier": "factory", "skill": "factory-story"}]
    assert [row["reportedState"] for row in result["tools"]] == [
        "qualified",
        "missing",
        "unverified",
        "unknown",
    ]
    assert result["tools"][-1]["fallback"] == "bounded repository inspection"
    assert "skill-collision" in {row["code"] for row in diagnostics}
    assert snapshot(center) == before


def test_discovery(center):
    from ai_factory.equip.equip_discovery import discover_skills
    from ai_factory.utils.scope import ScopeError

    skill = center / "skills/assets/skills/engineering/factory-story"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_bytes(b"customized")
    before = snapshot(center)
    result = discover_skills(center, identity(center.stat()))
    assert result["skills"] == {"factory-story": digest(b"customized")}
    with pytest.raises(ScopeError):
        discover_skills(center, (0, 0))
    assert snapshot(center) == before


def test_cli_plan(center, capsys):
    from ai_factory.commands.cli import main

    before = snapshot(center)
    assert (
        main(
            [
                "--json",
                "--workspace",
                str(center),
                "equip",
                "plan",
                "--profile",
                "site-ts",
            ]
        )
        == 3
    )
    result = json.loads(capsys.readouterr().out)
    assert result["writeSet"] == []
    assert result["plan"]["activation"]["enabled"] is False
    assert snapshot(center) == before
