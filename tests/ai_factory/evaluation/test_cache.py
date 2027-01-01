import json
from dataclasses import replace
from pathlib import Path

import pytest

from ai_factory.equip.evaluate import resolve_targets
from ai_factory.evaluation import storage
from ai_factory.evaluation.skillevaluator import Inventory, RunResult, collect_report
from ai_factory.evaluation.snapshot import stage


@pytest.mark.parametrize(
    "change",
    [
        "same",
        "asset",
        "mode",
        "rules",
        "settings",
        "version",
        "scanner",
        "unknown",
        "missing",
        "tamper",
        "refresh",
        "install",
        "incomplete",
        "config",
    ],
)
def test_cache(tmp_path, monkeypatch, change):
    monkeypatch.setenv("HOME", str(tmp_path))
    root = tmp_path / "example"
    root.mkdir()
    (root / "SKILL.md").write_text("skill")
    asset = root / "asset"
    asset.write_text("one")
    tool = Inventory(
        tmp_path / "fake",
        "",
        tuple((s, tmp_path / s, "1") for s in ("skillspector", "gitleaks")),
        rules_digest="rules",
        settings_digest="settings",
    )
    launches = []

    def launch(inventory, staged):
        launches.append(inventory)
        data = json.loads((Path(__file__).parent / "fixtures/valid.json").read_bytes())
        if change == "incomplete":
            data["results"][0]["status"] = "skipped"
        (
            staged.output
            / ("skillevaluator-output-" + "1" * 20 + "-" + "a" * 12 + ".json")
        ).write_text(json.dumps(data))
        return RunResult("completed", 0, report=collect_report(staged.output))

    monkeypatch.setattr(storage, "validate", launch)

    def evaluate(config="config", **options):
        with stage(resolve_targets(tmp_path, path=root)[0], tmp_path) as staged:
            run = storage.evaluate_run(
                tmp_path, [staged], tool, configuration_digest=config, **options
            )
        return run, json.loads((run / "manifest.json").read_bytes())["targets"][0]

    first, record = evaluate()
    raw = first / "raw" / record["targetId"] / "report.json"
    if change == "asset":
        asset.write_text("two")
    if change == "mode":
        asset.chmod(0o755)
    if change == "missing":
        raw.unlink()
    if change == "tamper":
        raw.write_bytes(raw.read_bytes() + b" ")
    tool = replace(
        tool,
        **{
            "rules": dict(rules_digest="new"),
            "settings": dict(settings_digest="new"),
            "version": dict(version="2"),
            "scanner": dict(scanners=tuple((s, p, "2") for s, p, _ in tool.scanners)),
            "unknown": dict(rules_digest=None),
        }.get(change, {}),
    )
    second, current = evaluate(
        "changed" if change == "config" else "config",
        refresh=change == "refresh",
        evaluated_install=change == "install",
    )
    assert first != second and first.exists()
    assert len(launches) == (1 if change == "same" else 2)
    if change == "same":
        assert current["cacheSource"] == {
            "runId": first.name,
            "targetId": record["targetId"],
            "rawDigest": record["rawDigest"],
        }
    else:
        assert current["cacheSource"] is None
