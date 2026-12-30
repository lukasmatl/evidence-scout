from ai_factory.equip.equip_plan import catalog
from ai_factory.equip.install_skills import install_skills
from ai_factory.resources.asset_store import verify_assets


def test_founder_install(tmp_path):
    expected = set("""
        account-brief campaign-draft discovery-plan demo-config demo-verify
        call-prep call-review scope-proposal delivery-plan release-evidence daily
    """.split())
    assets = verify_assets()
    rows = catalog(assets)
    assert {key for key, row in rows.items() if row["pack"] == "commercial"} == expected
    root = tmp_path / ".agents/skills"
    other = root / "other/SKILL.md"
    other.parent.mkdir(parents=True)
    other.write_text("local")
    options = dict(workspace=tmp_path, pack="commercial")
    errors, plan = install_skills({**options, "dry-run": True})
    assert not errors and set(plan["skills"]) == expected
    assert list(root.iterdir()) == [other.parent]
    assert not install_skills(options)[0]
    assert {path.name for path in root.iterdir()} == expected | {"other"}
    for name in expected:
        prefix = f"assets/skills/commercial/{name}/"
        files = {key.removeprefix(prefix): value for key, value in assets.items()
                 if key.startswith(prefix)}
        assert {"SKILL.md", "agents/openai.yaml"} <= files.keys()
        for relative, content in files.items():
            assert (root / name / relative).read_bytes() == content
    assert not install_skills(options)[1]["skills"]
    prompt = root / "daily/SKILL.md"
    prompt.write_text("edited")
    assert install_skills(options)[0]
    assert prompt.read_text() == "edited"
    assert other.read_text() == "local"
