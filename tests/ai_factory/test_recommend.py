import json

from ai_factory.commands.cli import main
from ai_factory.equip.recommend import rank


def test_constraints_and_order():
    metadata = provider("a")["metadata"]
    skills = [dict(id=name, metadata=metadata) for name in ("b", "a")]
    signals = [dict(id=name, state="present") for name in ("ci", "test")]

    def run(items, facts):
        return rank(items, facts, [], ["verification"], ["codex"], {"exclude": ["b"]})

    result = run(skills, signals)
    assert result == run(skills[::-1], signals[::-1])
    blocked, excluded = result["recommendations"]
    assert blocked["relevance"] == 100
    assert blocked["recommendation"] == "blocked"
    assert "Repository evidence (+25)" in blocked["reasons"]
    assert "Provide prerequisites: profile" in blocked["reasons"]
    metadata["maintenance"] = "high"
    row = run(skills, [])["recommendations"][0]
    assert "Additional maintenance (-10)" in row["reasons"]
    assert any("Check ci, test" in reason for reason in row["reasons"])
    assert row["alternatives"] == []
    metadata["prerequisites"]["required"] = []
    choice = rank(skills, [], [], ["verification"])["recommendations"][0]
    assert choice["alternatives"] == ["b"]
    assert excluded["recommendation"] == "exclude"


def test_empty(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(tmp_path))
    assert (
        main(
            [
                "equip",
                "recommend",
                "--workspace",
                str(tmp_path),
                "--goal",
                "verification",
                "--goal",
                "verification",
                "--agent",
                "codex",
                "--json",
            ]
        )
        == 0
    )
    report = json.loads(capsys.readouterr().out)
    assert report["recommendations"] and report["writeSet"] == []
    assert not list(tmp_path.iterdir())

    row = report["recommendations"][0]
    args = [
        "equip",
        "explain",
        row["skillId"],
        "--workspace",
        str(tmp_path),
        "--goal",
        "verification",
        "--agent",
        "codex",
    ]
    assert main(args + ["--json"]) == 0
    assert json.loads(capsys.readouterr().out)["recommendations"] == [row]
    assert main(args) == 0
    assert row["reasons"][0] in capsys.readouterr().out


def test_standalone(tmp_path, monkeypatch):
    from ai_factory.equip.recommend import recommend

    metadata = dict(
        capabilities=["verification.tdd"],
        workflows=[],
        lifecycle=["verification"],
        agents=["codex"],
        applicability={"any": ["ci", "test"]},
        prerequisites={"required": []},
        relationships={},
        installation={"scopes": ["project"]},
        maintenance="low",
        risk={"network": False},
    )
    catalog = [dict(id="sample", metadata=metadata)]
    monkeypatch.setattr(
        "ai_factory.equip.recommend.bundled_catalog", lambda: ([], catalog)
    )
    (tmp_path / "command-center/repositories").mkdir(parents=True)
    for name, tool in (("a", "npm"), ("b", "pnpm")):
        repo = tmp_path / name
        lock = "package-lock.json" if name == "a" else "pnpm-lock.yaml"
        (repo / ".git").mkdir(parents=True)
        (repo / lock).write_text("{}")
        (repo / "package.json").write_text(
            json.dumps({"packageManager": tool + "@9.0.0"})
        )

    def compose():
        errors, report = recommend(
            dict(workspace=str(tmp_path), goal=["verification"], agent=["codex"])
        )
        assert not errors
        return report

    first = compose()
    assert first["recommendations"]
    for name, path in (("a", "package-lock.json"), ("b", "pnpm-lock.yaml")):
        sources = {f["sourcePath"] for f in first["repositories"][name]["findings"]}
        assert sources.intersection({"package-lock.json", "pnpm-lock.yaml"}) == {path}
    skill = first["recommendations"][0]["skillId"]
    (tmp_path / "a/.factory").mkdir()
    (tmp_path / "a/.factory/skills.selection.json").write_text(
        json.dumps({"exclude": [skill]})
    )
    second = compose()
    assert second["repositories"]["b"] == first["repositories"]["b"]
    assert "verification.tdd" in second["unmetCapabilities"]
    assert skill not in {row["skillId"] for row in second["recommendations"]}


def provider(name):
    metadata = dict(
        capabilities=["verification.tdd"],
        workflows=[],
        lifecycle=["verification"],
        agents=["codex"],
        applicability={"any": ["ci", "test"]},
        prerequisites={"required": ["profile"]},
        relationships={},
        installation={"scopes": ["project"]},
        maintenance="low",
        risk={"network": False},
    )
    return dict(id=name, metadata=metadata)


def test_actionable_coverage():
    skill = provider("a")
    goals = ["verification.tdd"]
    installed = [dict(id="a", scope="project", compatible=True, shadowed=False)]
    signals = [dict(id="profile", state="present")]
    for decision, reason in [
        ({"exclude": ["a"]}, "Owner exclusion"),
        ({"defer": {"a": "later"}}, "Owner deferred"),
        ({}, "Provide prerequisites: profile"),
    ]:
        report = rank([skill], [], installed, goals, decisions=decision)
        assert report["unmetCapabilities"] == goals
        assert reason in report["recommendations"][0]["reasons"]

    reuse = rank([skill], signals, installed, goals)
    assert reuse["unmetCapabilities"] == []
    assert reuse["recommendations"][0]["recommendation"] == "reuse"

    skills = [skill, provider("b")]
    excluded = {"exclude": ["a"]}
    report = rank(skills, signals, installed, goals, decisions=excluded)
    assert report == rank(skills[::-1], signals, installed, goals, decisions=excluded)
    assert report["unmetCapabilities"] == []
    eligible, rejected = report["recommendations"]
    assert eligible["recommendation"] == "include"
    assert rejected["recommendation"] == "exclude"
    assert rejected["alternatives"] == ["b"]
