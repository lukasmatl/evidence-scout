import pytest

from ai_factory.commands.cli import main
from ai_factory.resources.asset_store import verify_assets


@pytest.mark.parametrize("scope", ["project", "global"])
def test_install_scout_pack(tmp_path, monkeypatch, scope):
    monkeypatch.setenv("HOME", str(tmp_path))
    args = ["equip", "install", "--pack", "code_scout", "--scope", scope]
    if scope == "project":
        args.extend(["--workspace", str(tmp_path)])
    target = tmp_path / ".agents/skills"
    assert main([*args, "--dry-run"]) == 0
    assert not target.exists()
    assert main(args) == 0
    assert len(list(target.iterdir())) == 10
    for path, content in verify_assets().items():
        if path.startswith("assets/skills/code_scout/"):
            installed = target / path.removeprefix("assets/skills/code_scout/")
            assert installed.read_bytes() == content
    assert all(not path.is_symlink() for path in target.rglob("*"))
    assert main(args) == 0
    local = target / "code-scout-cli/SKILL.md"
    local.write_text("custom")
    assert main(args) == 2
    assert local.read_text() == "custom"


def test_install_refuses_linked_destination(tmp_path):
    (tmp_path / ".agents").symlink_to(tmp_path)
    assert (
        main(
            [
                "equip",
                "install",
                "--scope",
                "project",
                "--workspace",
                str(tmp_path),
                "--pack",
                "code_scout",
            ]
        )
        == 2
    )
    assert not (tmp_path / "skills").exists()


def test_global_factory_then_all(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    args = ["equip", "install", "--scope", "global", "--pack"]
    target = tmp_path / ".agents/skills"
    assert main([*args, "missing"]) == 2
    assert not target.exists()
    assert main([*args, "factory"]) == 0
    assert {path.name for path in target.iterdir()} == {
        "ai-factory",
        "command-center-design",
    }
    assert (target / "command-center-design/references/options.md").is_file()
    assert main([*args, "all"]) == 0
    assert len(list(target.glob("*/SKILL.md"))) == 82
    assert main([*args, "all"]) == 0
    assert not any(path.is_symlink() for path in target.rglob("*"))


@pytest.mark.parametrize(
    "pack",
    [
        "engineering",
        "product",
        "specialists",
        "verification",
        "communication",
        "founder",
    ],
)
def test_project_catalog_pack(tmp_path, pack):
    from ai_factory.equip.equip_plan import LICENSE, catalog, closure

    assets = verify_assets()
    rows = catalog(assets)
    names = closure(rows, [name for name, row in rows.items() if row["pack"] == pack])
    args = [
        "equip",
        "install",
        "--pack",
        pack,
        "--scope",
        "project",
        "--workspace",
        str(tmp_path),
    ]
    assert main(args) == 0
    target = tmp_path / ".agents/skills"
    assert sorted(path.name for path in target.iterdir()) == names
    for name in names:
        bundle = target / name
        if rows[name]["provenance"]["origin"] == "local":
            assert not (bundle / "LICENSE.txt").exists()
        else:
            assert (bundle / "LICENSE.txt").read_bytes() == assets[LICENSE]
        for path in rows[name]["resources"]:
            if path.startswith("assets/"):
                assert (bundle / path.removeprefix("assets/")).is_file()
        assert "../../../references/" not in (bundle / "SKILL.md").read_text()
