import re
from decimal import Decimal

from ai_factory.equip.install_skills import install_skills


def test_scope_contract(tmp_path):
    assert not install_skills(dict(workspace=tmp_path, pack="commercial"))[0]
    prompt = (tmp_path / ".agents/skills/scope-proposal/SKILL.md").read_text()
    assert (
        'On no-fit return {"status":"blocked","reason":"no-fit"} and write nothing'
        in prompt
    )
    assert "stay in discovery" in prompt
    rows = re.findall(
        r"^\| (\w+)[^|]*\| (\d+) \| (\d+) \| (\d+) \| (\d+) \| (\d+) \|$", prompt, re.M
    )
    assert len(rows) == 4
    for row, (days, transfers) in zip(
        rows, [(0, False), (14, True), (15, True), (7, False)], strict=True
    ):
        credit = 75000 if transfers and days <= 14 else 0
        net = 550000 - credit
        assert list(map(int, row[1:])) == [550000, credit, net, net // 2, net // 2]
    draft = prompt.split("# Draft")[1].split("---")[0]
    assert len(re.findall(r"^\d\.", draft, re.M)) == 3
    assert draft.count("€2,750") == 2
    for term in (
        "Baseline",
        "Owner",
        "Dependencies",
        "Tax, media and usage",
        "staff capacity",
        "owner approval",
    ):
        assert term in draft
    ceiling = Decimal(5500) / 80
    assert 65 + 8 > ceiling
    assert f"73 hours exceeds {ceiling} hours" in draft
