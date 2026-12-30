"""Read-only commercial evidence handoff."""

import json
import re
from pathlib import Path

from .skill_input import read_bytes, require_input, sha256

TOOL_VERSION = 1
REQUIRED = ("schemaVersion", "accountId", "runId", "offerId", "payload")


def unique_object(pairs):
    obj = dict(pairs)
    require_input(len(obj) == len(pairs), "duplicate field")
    return obj


def validate_command(args):
    result = {"status": "invalid", "missingFields": [], "errors": []}
    if len(args) != 4 or args[:2] != ["validate", "--run-id"]:
        result["errors"].append("expected validate --run-id ID FILE")
        return result
    try:
        path = Path(args[3])
        require_input(".." not in path.parts, "invalid path")
        data = json.loads(read_bytes(path).decode(), object_pairs_hook=unique_object)
        require_input(isinstance(data, dict), "invalid object")
        missing = result["missingFields"]
        errors = result["errors"]
        if data.keys() - set(REQUIRED):
            errors.append("unexpected envelope fields")
        for key in REQUIRED:
            value = data.get(key)
            if value is None:
                missing.append(key)
            elif key == "schemaVersion":
                if type(value) is not int or value != 1:
                    errors.append("invalid schemaVersion")
            elif key == "payload":
                if not isinstance(value, dict) or value.keys() - {"notes", "source"}:
                    errors.append("invalid payload")
                    continue
                value.setdefault("source", None)
                for field in ("notes", "source"):
                    item = value.get(field)
                    if item is None and field == "notes":
                        missing.append("payload.notes")
                    elif item is not None and (
                        not isinstance(item, str) or not item.strip()
                    ):
                        errors.append("invalid payload." + field)
            elif not isinstance(value, str) or not re.fullmatch(
                r"[A-Za-z0-9_-]{1,128}", value
            ):
                errors.append("invalid " + key)
            elif key == "runId" and value != args[2]:
                errors.append("runId mismatch")
        if errors:
            return result
        if missing:
            result["status"] = "blocked"
            return result
        canonical = json.dumps([TOOL_VERSION, data], sort_keys=True, allow_nan=False)
        result.update(
            status="ready",
            fingerprint=sha256(canonical.encode()),
            toolVersion=TOOL_VERSION,
            computed={"source": data["payload"]["source"]},
        )
    except (OSError, ValueError, RuntimeError):
        result["errors"].append("invalid or unreadable commercial input")
    return result
