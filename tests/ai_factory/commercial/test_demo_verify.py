import hashlib
import json
from datetime import UTC, datetime

import pytest

from ai_factory.skills.demo import SAMPLE
from ai_factory.skills.demo_verify import CASES, decide, verify


def observations():
    for width in (390, 1440):
        for case, (state, writes, condition) in CASES.items():
            yield dict(case=case, viewport=width, expected=state, observed=state,
                       writes=writes, record_ids=["a"] * writes, reference_id="a",
                       network_attempts=0, overflow=False, commitments=[],
                       evidence=["trace"], **{condition: True})


@pytest.mark.parametrize("change", [
    {"writes": True}, {"network_attempts": 1}, {"overflow": True},
    {"record_ids": ["a", "a"]}, {"commitments": ["booked"]},
    {"observed": "confirmed", "expected": "confirmed"}, {"evidence": []},
])
def test_decision(change):
    rows = list(observations())
    assert not any(c["reasons"] for c in decide(rows))
    rows[0].update(change, passed=True)
    assert decide(rows)[0]["reasons"]
    assert decide(rows[:-1])[-1]["reasons"]


def test_gate(tmp_path):
    config = tmp_path / "config"
    config.write_text(json.dumps(SAMPLE))
    report = tmp_path / "report"
    digest = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
    data = dict(source="browser", revision="rev", config_sha256=digest(config),
                observations=list(observations()))
    report.write_text(json.dumps(data))
    args = config, datetime.now(UTC), "rev", report, tmp_path
    assert verify(*args)["status"] == "blocked"
    result = verify(*args, browser_digest=digest(report))
    assert result["status"] == "ready"
    assert not result["attempts"][0]["ready"]
    with pytest.raises(ValueError):
        verify(*args)
