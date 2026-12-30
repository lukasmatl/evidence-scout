from ai_factory.commands.cli import main
from ai_factory.resources.asset_store import verify_assets


def test_invariant_verification(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    name = "code-scout-invariant-verification"
    assets = verify_assets()
    reference = assets["assets/skills/code_scout/code-scout-cli/REFERENCE.md"].decode()
    for prompt, matches in [
        ("Check approved invariants or diff snapshots", True),
        ("Discover candidate invariants", False),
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
    content = skill.read_text()
    for command in [
        "code-scout invariant check --snapshot B",
        "code-scout invariant diff --from A --to B",
    ]:
        assert f"{command} --rules invariants.json --format json" in content
    assert "code-scout-change-verification" in content
    metadata = skill.parent / "agents/openai.yaml"
    if metadata.exists():
        assert f"${name}" in metadata.read_text()
    assert main(args) == 0
    skill.write_text("custom")
    assert main(args) == 2
    assert skill.read_text() == "custom"
