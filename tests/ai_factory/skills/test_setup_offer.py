import json
import subprocess

import pytest

from ai_factory.commands.cli import main
from ai_factory.resources.asset_store import verify_assets


def test_setup_instructions():
    skill = verify_assets()["assets/skills/factory/ai-factory/SKILL.md"].decode()
    assert "code-scout repos list --workspace PATH --format json" in skill
    assert "Wait for the user" in skill
    assert "manual root selection" in skill


@pytest.mark.parametrize(
    "repos, layout, selected, destination",
    [
        ([], "manual", [], None),
        (["."], "checkout", ["."], "."),
        ([".", "nested"], "checkout", ["."], "."),
        (["app"], "checkout", ["app"], "app"),
        (["app", "lib"], "shared", ["app", "lib"], "."),
    ],
)
def test_discovery_preview(tmp_path, monkeypatch, capsys, repos, layout, selected, destination):
    monkeypatch.setenv("HOME", str(tmp_path))
    root = tmp_path.resolve() / "workspace"
    root.mkdir()
    for repo in repos:
        subprocess.run(["git", "init", "-q", root / repo], check=True)
    assert main(["setup", "--all", "--dry-run", "--json", "--workspace", str(root)]) == 0
    preview = json.loads(capsys.readouterr().out)
    offer = preview["recommendation"]
    assert offer["layout"] == layout
    assert offer["checkouts"] == [str(root / repo) for repo in repos]
    assert offer["selected"] == [str(root / repo) for repo in selected]
    assert offer["center"] == (
        str(root / destination / ".evidence-scout/factory") if destination else None
    )
    assert preview["workspace"] == str(root)
    assert not list(root.rglob(".evidence-scout"))


def test_failed_discovery(tmp_path, monkeypatch):
    from ai_factory.commands.centers import setup_offer

    monkeypatch.setenv("PATH", "")
    (tmp_path / ".git").mkdir()
    offer = setup_offer(tmp_path)
    assert offer["layout"] == "manual"
    assert offer["diagnostics"]
    assert offer["center"] is None
