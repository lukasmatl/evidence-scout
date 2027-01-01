import json
from pathlib import Path


def test_observed_tier_one_reports():
    for name, code, status in (("valid", 0, "passed"), ("invalid", 1, "failed")):
        path = Path(__file__).with_name("fixtures") / f"{name}.json"
        report = json.loads(path.read_text())
        assert report["version"] == "1.5.0"
        assert report["exit"] == code
        assert report["overall_status"] == status
        assert report["overall_passed"] is (code == 0)
        assert report["incomplete_scans"] == []
        assert len(report["results"]) == 12
        schema = report["results"][0]
        assert schema["status"] == status
        if code:
            assert schema["findings"][0]["check_name"] == "frontmatter_format"
