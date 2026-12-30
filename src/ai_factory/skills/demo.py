"""Validate the approved synthetic fixture against a trusted draft creation time."""

import json
from datetime import UTC, datetime, timedelta

from .commercial import unique_object
from .skill_input import read_bytes

SAMPLE = {
    "schemaVersion": 1,
    "accountId": "sample-001",
    "template": "quote-intake",
    "locale": "en-GB",
    "timezone": "Atlantic/Canary",
    "displayName": "Sample Charter Desk",
    "mode": "demo",
    "connectors": {"crm": "simulated", "email": "disabled", "calendar": "disabled"},
    "humanApproval": ["quote", "availability", "booking"],
    "scenarios": ["missing-date", "duplicate", "timeout-after-write"],
    "expiryDays": 7,
    "route": {"from": "Gran Canaria", "to": "Madrid", "passengers": 4},
}


def validate_demo(path, scope, created_at, *, now=None):
    if scope != "quote-intake":
        return {"status": "needs_scope"}
    try:
        config = json.loads(read_bytes(path).decode(), object_pairs_hook=unique_object)
        current = (now or datetime.now(UTC)).astimezone(UTC)
        age = current - created_at.astimezone(UTC)
        if (
            created_at.utcoffset() is not None
            and timedelta() <= age < timedelta(days=7)
            and config == SAMPLE
            and type(config["schemaVersion"]) is int
            and type(config["route"]["passengers"]) is int
        ):
            return {
                "status": "ready_for_test",
                "config": config,
                "scenarios": config["scenarios"],
            }
    except (ValueError, OSError, RuntimeError, OverflowError):
        pass
    return {"status": "blocked"}
