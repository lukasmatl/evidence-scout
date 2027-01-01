import json

from ai_factory.evaluation.models import Identity
from ai_factory.evaluation.normalize import normalize_findings


def test_findings(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    base = dict(
        check_name="lint",
        severity="Low",
        path="SKILL.md",
        line=2,
        message="password=PRIVATE line 2 run_id=abc\n excerpt SECRET /outside",
    )

    def scan(*items, target="one"):
        return normalize_findings(
            Identity("local", target, "project"),
            [{"validator": "lint", "findings": items}],
        )

    shifted = dict(
        base,
        line=7,
        severity="HIGH",
        message=base["message"].replace("2 run_id=abc", "7 run_id=xyz"),
    )
    (result,) = scan(base, shifted, base)
    assert (result.count, result.original_severity, result.severity) == (
        3,
        "HIGH",
        "high",
    )
    assert result.fingerprint == scan(base)[0].fingerprint
    assert result.fingerprint != scan(base, target="two")[0].fingerprint
    for changes in (
        dict(path="other"),
        dict(check_name="other"),
        dict(message="other"),
    ):
        assert len(scan(base, {**base, **changes})) == 2
    vendor = dict(base, fingerprint="SECRET")
    assert len(scan(vendor, dict(vendor, message="other"))) == 1
    (unknown,) = scan(dict(vendor, severity="novel", path="/outside", line=None))
    assert unknown.severity == "unclassified"
    assert unknown.relative_path is unknown.line is None
    for finding in (result, unknown):
        for token in ("PRIVATE", "SECRET", "excerpt", "outside"):
            assert token not in json.dumps(finding.to_dict()) + str(finding)
