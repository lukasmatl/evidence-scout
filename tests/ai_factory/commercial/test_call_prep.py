import json
import re

from ai_factory.equip.install_skills import install_skills


def test_call_prep_contract(tmp_path):
    assert not install_skills(dict(workspace=tmp_path, pack="commercial"))[0]
    prompt = (tmp_path / ".agents/skills/call-prep/SKILL.md").read_text()
    fallback = prompt.split("```markdown\n")[1].split("```")[0]
    assert "Missing or failed checks" in prompt
    assert "mismatched fingerprints" in prompt
    assert "no demo link" in prompt and "Discovery only" in fallback
    assert not any(
        term in fallback for term in ("http", "](", "missing-date", "savings")
    )
    assert "Omit unverified savings" in prompt
    assert "Block before drafting on opt-out" in prompt
    assert json.loads(prompt.split("`")[1])["status"] == "blocked"
    verified = prompt.split("replacement\n`")[1].split("`")[0]
    assert verified.count("missing-date") == 1 and "ask-date" in verified
    for agenda in (fallback, re.sub("9–13 .*", verified, fallback)):
        assert re.findall(r"^([0-9]+–[0-9]+)", agenda, re.M) == [
            "0–2",
            "2–6",
            "6–9",
            "9–13",
            "13–16",
            "16–18",
            "18–20",
        ]
        for term in (
            "last request",
            "minutes each",
            "exception",
            "sign-off",
            "2027-01-05",
        ):
            assert term in agenda
