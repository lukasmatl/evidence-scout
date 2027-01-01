from types import SimpleNamespace

import pytest

from ai_factory.evaluation.skillevaluator import ProbeError, probe


def tool(path, output):
    path.write_text(f"#!/bin/sh\necho '{output}'\n")
    path.chmod(0o700)
    return path


def test_preflight(tmp_path, monkeypatch):
    skill = tmp_path / "skill"
    skill.mkdir()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(skill)
    monkeypatch.setenv("PATH", f".:{skill}:{tmp_path}")
    good = "skillevaluator, version 1.5.0"
    shadow = tool(skill / "skillevaluator", "private")
    with pytest.raises(ProbeError, match="Missing"):
        probe([skill])
    default = tmp_path / "skillevaluator"
    default.symlink_to(shadow)
    with pytest.raises(ProbeError, match="Unsafe"):
        probe([skill])
    default.unlink()
    tool(default, "private")
    with pytest.raises(ProbeError, match="Malformed") as error:
        probe([skill])
    assert "private" not in str(error.value)
    tool(default, "skillevaluator, version 1.6.0")
    with pytest.raises(ProbeError, match="Unsupported"):
        probe([skill])
    configured = tool(tmp_path / "custom tool", good)
    with pytest.raises(ProbeError, match="skillspector"):
        probe([skill], configured)
    tool(tmp_path / "skillspector", "SkillSpector v2.13.7")
    tool(tmp_path / "gitleaks", "8.30.0")
    inventory = probe([skill], configured)
    assert inventory.search == str(tmp_path.resolve())
    assert not inventory.cacheable
    command = inventory.scan_command(SimpleNamespace(skill=skill, output=tmp_path))
    assert command[0] == str(configured.resolve())
    assert "--no-llm" in command
    assert [item[2] for item in inventory.scanners] == ["2.13.7", "8.30.0"]
