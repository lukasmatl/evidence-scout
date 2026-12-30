import json

from ai_factory.equip.install_skills import install_skills


def test_discovery_contract(tmp_path):
    errors, _ = install_skills(dict(workspace=tmp_path, pack="commercial"))
    assert not errors
    prompt = (tmp_path / ".agents/skills/discovery-plan/SKILL.md").read_text()
    brief = json.loads(prompt.split("```json")[1].split("```")[0])
    assert brief["accountId"] == "sample"
    assert brief["offerId"] == "triage"
    assert brief["label"] == "hypothesis"
    assert brief["unknowns"] and brief["disqualifiers"]
    questions = brief["questions"]
    assert len(set(questions)) == len(questions) == 5
    for question, topic in zip(questions, ["recent", "cost", "approve", "safely", "When"]):
        assert topic in question and question.endswith("?")
    assert 'With neither, return {"status":"needs_scope"} without writing' in prompt
    assert '{"status":"blocked"} without writing' in prompt
