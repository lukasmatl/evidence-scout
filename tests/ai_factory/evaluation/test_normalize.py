import json
from pathlib import Path

import pytest

from ai_factory.evaluation.normalize import decode
from ai_factory.evaluation.skillevaluator import Inventory, RawReport, RunResult


@pytest.fixture
def sample(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)

    def load(name="valid", scanners=("skillspector", "gitleaks")):
        path = Path(__file__).with_name("fixtures") / f"{name}.json"
        data = json.loads(path.read_text())
        tool = Inventory(
            tmp_path / "factory", "", tuple((s, tmp_path / s, "1") for s in scanners)
        )
        return tool, RunResult(
            "completed", data["exit"], report=RawReport(b"", "", data)
        )

    return load


def test_samples(sample):
    for name in ("valid", "invalid"):
        result = decode(*sample(name))
        assert result.failure_kind is None
        assert result.blocking == (name == "invalid")
        assert sum(c.completed for c in result.checks) == 9
    assert decode(*sample(), audit=True).failure_kind


def test_mixed(sample):
    tool, run = sample("invalid")
    rows = run.report.data["results"]
    rows.append(rows[0])
    rows[2]["status"] = "skipped"
    rows[3]["status"] = "error"
    rows.pop(4)
    result = decode(tool, run)
    assert result.blocking and result.failure_kind
    assert len(result.checks) == 9
    assert sum(c.completed for c in result.checks) == 6


def test_fail_closed(sample):
    assert decode(*sample(scanners=("skillspector",))).failure_kind == "missing_scanner"
    tool, run = sample()
    run.report.data["overall_status"] = "unknown"
    assert decode(tool, run).failure_kind == "invalid_verdict"
    assert (
        decode(tool, RunResult("completed", 2, report=sample()[1].report)).failure_kind
        == "process_error"
    )
