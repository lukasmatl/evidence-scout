import json
import re

from ai_factory.equip.install_skills import install_skills


def test_review_contract(tmp_path):
    errors, _ = install_skills(dict(workspace=tmp_path, pack="commercial"))
    assert not errors
    prompt = (tmp_path / ".agents/skills/call-review/SKILL.md").read_text()
    assert "reject any supplied note or reference outside the allowlist" in prompt
    assert '"status":"blocked"' in prompt
    score = json.loads(prompt.split("```json")[1].split("```")[0])
    weights = dict(manual=2, delay=2, owner=2, safe=2, decision=1, stack=1)
    assert list(score["signals"]) == list(weights)
    notes = {
        "N1": "Yesterday I retyped six requests",
        "N2": "Rework takes two hours each Friday",
    }
    for key, (status, points, citation, excerpt) in score["signals"].items():
        if points:
            assert status == "yes" and points == weights[key]
            assert notes[citation] == excerpt
        else:
            assert (status, citation, excerpt) == ("unknown", None, None)
    assert sum(row[1] for row in score["signals"].values()) == score["total"] == 4
    rows = re.findall(r"^\| (.*?) \| (\d+) \| (.*?) \|$", prompt, re.M)
    assert len(rows) == 9
    for signals, total, action in rows:
        keys = signals.split()
        assert sum(weights[k] for k in keys if k != "declined") == int(total)
        if "declined" in keys:
            assert action == "close"
        elif int(total) < 4:
            assert action == "stop custom work"
        elif int(total) < 7:
            assert action == "resolve one gap"
        elif "owner" not in keys:
            assert action == "resolve owner"
        elif "safe" not in keys:
            assert action == "resolve safe boundary"
        else:
            assert action == "sprint"
