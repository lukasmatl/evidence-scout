import json
import subprocess
import sys
from pathlib import Path

import pytest

from ai_factory.commands.options import parse_invocation

EXAMPLES = [
    "evaluate --workspace .",
    "evaluate --workspace . --pack code_scout",
    "evaluate --workspace . --skill code-scout-change-verification",
    "evaluate --workspace . --path ../external-skill --tier 1 --json",
    "evaluate --workspace . --pack engineering --refresh",
    "report --workspace .",
    "report --workspace . --run-id RUN_ID --json",
    "report --workspace . --run-id NEW_ID --compare OLD_ID",
    "install --scope project --workspace . --pack engineering --evaluate",
]

INSTALL = "install --scope project --workspace . --pack engineering"


def test_install_incomplete(tmp_path):
    result = run(["equip", *EXAMPLES[-1].split(), "--json"], tmp_path)
    assert result.returncode == 4
    assert json.loads(result.stdout)["evaluation"]["decision"] == "incomplete"
    assert not (tmp_path / ".agents").exists()


def run(args, root):
    result = subprocess.run(
        [str(Path(sys.executable).with_name("factory")), *args],
        cwd=root,
        env={"HOME": str(root), "PATH": ""},
        capture_output=True,
        text=True,
        timeout=90,
    )
    if result.returncode == 64:
        assert not list(root.iterdir())
    return result


@pytest.mark.parametrize(
    "line",
    [
        "evaluate --pack a --pack b",
        "evaluate --skill a --path b",
        "evaluate --pack a --skill b",
        "evaluate --pack a --path b",
        "evaluate --tier 2",
        "evaluate --path=",
        "evaluate --compare x",
        "report --refresh",
        "report --run-id=",
        "report --unknown",
        INSTALL + " --tier 1",
        "install --scope global --pack all --evaluate",
        "install --scope project --pack all --evaluate",
        "install --scope global --workspace . --pack all",
        "install --scope project --workspace . --evaluate",
    ],
)
def test_invalid(line, tmp_path):
    assert run(["equip", *line.split()], tmp_path).returncode == 64


def test_legacy_install():
    assert parse_invocation(["equip", *INSTALL.split()])
    assert parse_invocation("equip install --scope global --pack all".split())


def test_installed_history(tmp_path):
    def invoke(line, code=0):
        result = run(["equip", *line.split(), "--json"], tmp_path)
        assert str(tmp_path) not in result.stdout
        assert result.returncode == code, result
        data = json.loads(result.stdout)
        assert data["exitCode"] == code
        return data.get("evaluation")

    invoke("report", 2)
    invoke("report --run-id ../bad", 2)
    skill = tmp_path / ".agents/skills/sample"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("PRIVATE_EXCERPT token=SECRET_CREDENTIAL")
    runs = []
    for mode in [
        "",
        "--skill sample",
        "--pack engineering",
        "--path .agents/skills/sample --refresh",
    ]:
        report = invoke("evaluate " + mode, 4)
        assert report["decision"] == "incomplete"
        assert "PRIVATE_EXCERPT" not in str(report)
        assert "SECRET_CREDENTIAL" not in str(report)
        runs.append(report)
    assert invoke("report") == runs[-1]
    assert invoke("report --run-id " + runs[0]["runId"]) == runs[0]
    human = run(["equip", "report"], tmp_path)
    assert human.returncode == 0
    assert runs[-1]["runId"] in human.stdout
    assert runs[-1]["targets"][0]["failureKind"] in human.stdout


def test_compare(tmp_path, monkeypatch):
    from datetime import UTC, datetime

    from ai_factory.evaluation.models import (
        CheckOutcome,
        Execution,
        Finding,
        Identity,
        Probe,
        TargetResult,
    )
    from ai_factory.evaluation.storage import Attempt, publish_run

    monkeypatch.setenv("HOME", str(tmp_path))

    def target(skill, count, origin="local", done=True, version="1"):
        findings = (
            (
                Finding(
                    "rule",
                    "high",
                    "high",
                    "safe",
                    "fp",
                    line=count,
                    count=count,
                    check="security",
                ),
            )
            if count
            else ()
        )
        result = TargetResult(
            Identity(origin, skill, "project"),
            Probe("tool", version, version),
            Execution("complete" if done else "failed"),
            "block",
            (CheckOutcome("security", done),),
            findings,
        )
        return Attempt(result, skill, "digest")

    def publish(policy, *attempts):
        return publish_run(
            tmp_path,
            attempts,
            started=datetime.now(UTC),
            configuration_digest="config",
            policy_version=policy,
        ).name

    old = publish(
        "1", target("a", 3), target("gone", 1), target("skip", 1), target("origin", 1)
    )
    new = publish(
        "2",
        target("origin", 1, "other"),
        target("skip", 0, done=False),
        target("a", 2, version="2"),
    )
    args = ["equip", "report", "--compare", old]
    result = run(args + ["--json"], tmp_path)
    assert result.returncode == 0
    diff = json.loads(result.stdout)["comparison"]
    assert (diff["oldRunId"], diff["newRunId"]) == (old, new)
    assert diff["counts"] == dict(unchanged=2, resolved=1, added=0, unassessed=4)
    assert diff["changes"] == ["coverage", "policy", "scanner", "tool"]
    assert [row["skillId"] for row in diff["findings"]] == [
        "a",
        "a",
        "gone",
        "origin",
        "skip",
        "origin",
    ]
    explicit = args + ["--run-id", new]
    assert json.loads(run(explicit + ["--json"], tmp_path).stdout)["comparison"] == diff
    assert f"Old {old} · New {new}" in run(args, tmp_path).stdout
    assert (
        run(
            ["equip", "report", "--compare", "00000000-0000-4000-8000-000000000000"],
            tmp_path,
        ).returncode
        == 2
    )


def test_documented_commands(tmp_path):
    guide = Path(__file__).parents[3] / "docs/ai_factory/README.md"
    lines = guide.read_text().splitlines()
    for example in EXAMPLES:
        assert "factory equip " + example in lines
        assert parse_invocation(["equip", *example.split()])
    for command, flag in zip(
        ("evaluate", "report", "install"),
        ("--refresh", "--compare", "--evaluate"),
        strict=True,
    ):
        result = run(["equip", command, "--help"], tmp_path)
        assert result.returncode == 0
        assert flag in result.stdout
    preview = run(["equip", *EXAMPLES[-1].split(), "--dry-run"], tmp_path)
    assert preview.returncode == 4
    assert (tmp_path / ".evidence-scout/factory/evaluations/index.json").exists()
    assert not (tmp_path / ".agents").exists()
