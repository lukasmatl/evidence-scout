import json

from ai_factory.equip.install_skills import install_skills


def test_release_examples(tmp_path):
    assert not install_skills(dict(workspace=tmp_path, pack="commercial"))[0]
    prompt = (tmp_path / ".agents/skills/release-evidence/SKILL.md").read_text()
    source, replacement = [
        json.loads(part.split("```")[0]) for part in prompt.split("```json")[1:]
    ]
    for artifact in ("a.log", "b.log"):
        (tmp_path / artifact).write_text("synthetic")
    for status, results in [
        ("CLEAN", source["results"]),
        ("BLOCKED", [source["results"][0], replacement]),
    ]:
        rows = prompt.split("# Draft evidence — " + status)[1].split("\n\n")
        passed = []
        for (case, task, expected), result in zip(source["cases"], results, strict=True):
            assert result[:4] == [case, task, source["revision"], source["environment"]]
            outcome, actual, artifact = result[4:]
            assert (tmp_path / artifact).is_file()
            passed.append(outcome == "PASS" and actual == expected)
            if status == "CLEAN" or case == "B":
                assert " | ".join(result[:5] + [expected, actual, artifact]) in "\n".join(rows)
        assert all(passed) == (status == "CLEAN")
