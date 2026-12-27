from ai_factory.commands.cli import main
from ai_factory.resources.asset_store import verify_assets


def test_git_history(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    name = "code-scout-git-history"
    assets = verify_assets()
    reference = assets["assets/skills/code_scout/code-scout-cli/REFERENCE.md"].decode()
    for prompt, matches in [
        ("Inspect recent commits", True),
        ("Index freshness", False),
    ]:
        (row,) = [
            line for line in reference.splitlines() if line.startswith("| " + prompt)
        ]
        assert (name in row) == matches
    args = [
        "equip",
        "install",
        "--pack",
        "code_scout",
        "--scope",
        "project",
        "--workspace",
        str(tmp_path),
    ]
    assert main(args) == 0
    skill = tmp_path / ".agents/skills" / name / "SKILL.md"
    assert "repos history SELECTOR" in skill.read_text()
    assert main(args) == 0
    skill.write_text("custom")
    assert main(args) == 2
    assert skill.read_text() == "custom"
