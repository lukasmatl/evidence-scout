import json
from pathlib import Path
from threading import Event

import pytest

from ai_factory.equip import evaluate
from ai_factory.evaluation import storage
from ai_factory.evaluation.skillevaluator import Inventory, RunResult, collect_report


@pytest.mark.parametrize("case", ["timeout", "mutation", "cancel", "missing", "write"])
def test_serial(tmp_path, monkeypatch, case):
    monkeypatch.setenv("HOME", str(tmp_path))
    targets = [
        evaluate.Target(name, name, "bundled", files={"SKILL.md": (b"skill", 0o600)})
        for name in ("b", "a")
    ]
    monkeypatch.setattr(evaluate, "resolve_targets", lambda *a, **k: targets)
    tool = Inventory(
        tmp_path / "fake",
        "",
        tuple((name, tmp_path / name, "1") for name in ("skillspector", "gitleaks")),
        rules_digest="rules",
        settings_digest="settings",
    )
    if case != "missing":
        monkeypatch.setattr(evaluate, "probe", lambda *a, **k: tool)
    event = Event()
    calls = []

    def launch(tool, staged, **kwargs):
        calls.append(staged.skill.name)
        if staged.skill.name == "a":
            if case == "timeout":
                return RunResult("timed out", None)
            if case == "mutation":
                (staged.skill / "SKILL.md").write_text("changed")
            if case == "cancel":
                event.set()
        report = Path(__file__).parent / "fixtures/valid.json"
        data = json.loads(report.read_bytes())
        for row in data["results"]:
            row["findings"] = []
        (
            staged.output
            / ("skillevaluator-output-" + "1" * 20 + "-" + "a" * 12 + ".json")
        ).write_text(json.dumps(data))
        return RunResult("completed", 0, report=collect_report(staged.output))

    monkeypatch.setattr(storage, "validate", launch)

    def run():
        return evaluate.evaluate(tmp_path, search="", refresh=True, cancel=event)

    if case == "write":

        def fail(*args):
            raise OSError("disk full")

        monkeypatch.setattr(storage, "_write", fail)
        with pytest.raises(OSError):
            run()
        return
    first = run()
    summary = json.loads((first / "summary.json").read_bytes())
    a, b = summary["targets"]
    assert summary["decision"] == "incomplete"
    if case == "missing":
        assert "Missing evaluator" in a["failureKind"]
        assert not calls
    elif case == "cancel":
        assert calls == ["a"]
        assert b["execution"] == "cancelled"
    else:
        assert a["failureKind"] == (
            "timed out" if case == "timeout" else "snapshot_changed"
        )
        assert b["decision"] == "pass"
        assert (first / "raw" / b["targetId"] / "report.json").is_file()
        assert (first / "raw" / a["targetId"] / "report.json").exists() == (
            case == "mutation"
        )
        assert run() != first
        assert calls == ["a", "b"] * 2


def test_install_gate(tmp_path, monkeypatch):
    from ai_factory.equip.install_skills import install_skills

    monkeypatch.setenv("HOME", str(tmp_path))
    tool = Inventory(
        tmp_path / "fake",
        "",
        tuple((name, tmp_path / name, "1") for name in ("skillspector", "gitleaks")),
        rules_digest="rules",
        settings_digest="settings",
    )
    monkeypatch.setattr(evaluate, "probe", lambda *a, **k: tool)
    calls = []
    mode = "pass"

    def launch(tool, staged, **kwargs):
        calls.append(staged.skill.name)
        data = json.loads((Path(__file__).parent / "fixtures/valid.json").read_bytes())
        if mode == "pass" or len(calls) != 2:
            for row in data["results"]:
                row["findings"] = []
        elif mode == "block":
            data["results"][0]["findings"][0]["severity"] = "high"
        report = staged.output / (
            "skillevaluator-output-" + "1" * 20 + "-" + "a" * 12 + ".json"
        )
        report.write_text(json.dumps(data))
        return RunResult("completed", 0, report=collect_report(staged.output))

    monkeypatch.setattr(storage, "validate", launch)
    options = dict(workspace=tmp_path, scope="project", pack="engineering")
    evaluate.evaluate(tmp_path, pack="engineering")
    expected = calls.copy()
    assert len(expected) >= 2
    calls.clear()
    mode = "block"
    summary = {}
    diagnostics, installation = install_skills(dict(options, evaluate=True), summary)
    assert calls == expected
    assert diagnostics and installation is None
    assert summary["decision"] == "block"
    assert not (tmp_path / ".agents").exists()
    from ai_factory.equip import install_skills as installer

    bundles = installer.resolve_pack("engineering")
    prior = expected[0]
    destination = tmp_path / ".agents/skills"
    for relative, content in bundles[prior].items():
        path = destination / prior / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    lock = tmp_path / "factory.lock"
    lock.write_bytes(b"prior")

    def snapshot():
        return {
            p: p.read_bytes() if p.is_file() else None for p in destination.rglob("*")
        }

    before = snapshot()
    calls.clear()
    assert install_skills(dict(options, evaluate=True), summary)[1] is None
    assert calls == expected
    assert snapshot() == before
    assert lock.read_bytes() == b"prior"
    mode = "warn"
    calls.clear()
    assert install_skills(dict(options, evaluate=True), summary)[1]
    assert summary["decision"] == "warn"
    monkeypatch.setattr(storage, "validate", lambda *a, **k: pytest.fail())
    assert install_skills(options)[1]
    assert install_skills(dict(scope="global", pack="engineering"))[1]
