import json

from ai_factory.equip.install_skills import install_skills


def test_account(tmp_path):
    options = dict(workspace=tmp_path, pack="commercial")
    target = tmp_path / ".agents/skills/account-brief/SKILL.md"
    for pack in ("commercial", "all"):
        errors, result = install_skills({**options, "pack": pack, "dry-run": True})
        assert not errors and "account-brief" in result["skills"]
        assert not target.exists()
    assert not install_skills(options)[0]
    assert install_skills(options)[1]["skills"] == []
    prompt = target.read_text()
    draft = json.loads(prompt.split("```json")[1].split("```")[0])
    assert draft["doNotContact"] and draft["nextAction"] == "Internal review only"
    assert draft["permission"] == "unknown"
    assert draft["observations"] == [
        dict(sourceId="s1", url="https://example.invalid/demo",
             date="2026-01-02", text="Demo form visible")
    ]
    assert "Reject\ninvented references" in prompt
    assert "blocked" in prompt
    target.write_text("edited")
    assert install_skills(options)[0]
    assert target.read_text() == "edited"
