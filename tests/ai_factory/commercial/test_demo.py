import json
from datetime import UTC, datetime, timedelta

from ai_factory.skills.demo import SAMPLE, validate_demo


def test_preview(tmp_path):
    path = tmp_path / "demo.json"
    start = datetime(2026, 1, 1, tzinfo=UTC)

    def check(scope="quote-intake", days=1, **changes):
        path.write_text(json.dumps(SAMPLE | changes))
        return validate_demo(path, scope, start, now=start + timedelta(days=days))

    assert check() == {
        "status": "ready_for_test",
        "config": SAMPLE,
        "scenarios": SAMPLE["scenarios"],
    }
    for scope in ("local-visit", "ambiguous"):
        assert check(scope) == {"status": "needs_scope"}
    for changes in [
        {"email": "person@example.invalid"},
        {"displayName": "Other"},
        {"connectors": SAMPLE["connectors"] | {"crm": "live"}},
        {"route": SAMPLE["route"] | {"passengers": 5}},
        {"humanApproval": []},
        {"expiryDays": 8},
        {"schemaVersion": True},
    ]:
        assert check(**changes) == {"status": "blocked"}
    assert check(days=7) == {"status": "blocked"}
