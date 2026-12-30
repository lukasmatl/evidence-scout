import json
from graphlib import CycleError, TopologicalSorter

import pytest

from ai_factory.equip.install_skills import install_skills


def test_delivery_contract(tmp_path):
    assert not install_skills(dict(workspace=tmp_path, pack="commercial"))[0]
    prompt = (tmp_path / ".agents/skills/delivery-plan/SKILL.md").read_text()
    record = json.loads(
        next(line for line in prompt.splitlines() if line.startswith('{"scopeId"'))
    )
    assert record == dict(
        scopeId="quote",
        revision=3,
        acceptanceId="OK3",
        approver="Sam",
        status="accepted",
    )
    assert "Missing, draft or stale acceptance returns immediately" in prompt
    assert '"reason":"acceptance-mismatch"' in prompt
    plan = json.loads(prompt.split("```json")[1].split("```")[0])
    assert set(plan) == {"name", "description", "branchName", "userStories"}
    assert "OK3" in plan["description"]
    stories = plan["userStories"]
    graph = {story["id"]: story["dependsOn"] for story in stories}
    assert len(graph) == len(stories)
    assert set(TopologicalSorter(graph).static_order()) == set(graph)
    assert all(story["passes"] is False for story in stories)
    checks = [story["acceptanceCriteria"][0] for story in stories]
    assert [check.split(":")[0] for check in checks] == ["A1", "A2"]
    assert all("staging" in check and "observe" in check for check in checks)
    assert "zero drafts" in checks[1]
    assert "rollback" in stories[-1]["acceptanceCriteria"][-1]
    assert "Reject missing references, duplicate IDs" in prompt
    assert "self edges and cycles" in prompt
    graph["US-001"] = ["US-002"]
    with pytest.raises(CycleError):
        list(TopologicalSorter(graph).static_order())
