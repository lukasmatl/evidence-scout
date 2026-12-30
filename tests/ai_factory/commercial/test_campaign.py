import json
import re

import pytest

from ai_factory.equip.install_skills import install_skills


@pytest.fixture
def campaign(tmp_path):
    assert not install_skills(dict(workspace=tmp_path, pack="commercial"))[0]
    return (tmp_path / ".agents/skills/campaign-draft/SKILL.md").read_text()


def test_shared_copy(campaign):
    draft = campaign.split("~~~md")[1].split("~~~")[0]
    assert re.findall(r"^(E-.) .*?Engineering leads,", draft, re.M) == ["E-A", "E-B"]
    assert draft.count("[E1]") == 2
    assert "See a failed build routed to a reviewer. [E1]" in draft
    for field in (
        "Audience",
        "CTA on both and landing",
        "Questions",
        "Response owner",
        "Attribution",
        "Stop rule",
        "Missing proof",
    ):
        assert draft.count(field + ":") == 1


def test_rejected_claims(campaign):
    proof = {"E1": ("E", "Reviewer routing"), "X1": ("X", "Reviewer routing")}
    cases = json.loads(campaign.split("~~~json")[1].split("~~~")[0])
    assert [case["proof"] for case in cases] == ["E1", "X1", "absent"]
    assert cases[0]["claim"] == "Guaranteed savings"
    for case in cases:
        assert case["remove"] is True
        assert proof.get(case["proof"]) != (case["offer"], case["claim"])
    assert (
        'return {"status":"blocked","reason":"mixed-offers"} and write nothing'
        in campaign
    )
