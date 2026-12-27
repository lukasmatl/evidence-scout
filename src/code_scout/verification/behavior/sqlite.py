"""Opt-in paired observations of fixed, disposable SQLite fixture actions."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass

from code_scout.verification.behavior.comparison import InvalidObservation, parse_json
from code_scout.verification.behavior.database import compare_mutation

_SCHEMA = "CREATE TABLE items (id INTEGER PRIMARY KEY, value TEXT NOT NULL)"
_TABLES = {"items": ("id",)}
_MAX_BYTES = 1024 * 1024
_ACTIONS = {
    "insert": "INSERT INTO items (id, value) VALUES (:id, :value)",
    "update": "UPDATE items SET value = :value WHERE id = :id",
    "delete": "DELETE FROM items WHERE id = :id",
}


@dataclass(frozen=True)
class SQLiteObservation:
    document: bytes
    passed: bool


def _encode(value) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def _digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _valid_row(row, fields):
    return (
        isinstance(row, dict)
        and row.keys() == fields
        and type(row["id"]) is int
        and -(2**63) <= row["id"] < 2**63
        and ("value" not in fields or isinstance(row["value"], str))
    )


def _fixture(raw: bytes, limit: int):
    value = parse_json(raw, max_json_bytes=limit, side="SQLite fixture")
    if not isinstance(value, dict) or value.keys() != {"seed", "action"}:
        raise InvalidObservation(
            "SQLite fixture", "Expected seed and fixed action only"
        )
    seed, action = value["seed"], value["action"]
    if (
        not isinstance(seed, list)
        or any(not _valid_row(row, {"id", "value"}) for row in seed)
        or len({row["id"] for row in seed}) != len(seed)
    ):
        raise InvalidObservation("SQLite fixture", "Invalid or duplicate seed row")
    if not isinstance(action, dict) or action.get("operation") not in (
        "insert",
        "update",
        "delete",
    ):
        raise InvalidObservation("SQLite fixture", "Unknown fixed action")
    operation = action["operation"]
    fields = {"id"} if operation == "delete" else {"id", "value"}
    parameters = {key: val for key, val in action.items() if key != "operation"}
    if not _valid_row(parameters, fields):
        raise InvalidObservation("SQLite fixture", "Invalid action parameters")
    return seed, action


def _snapshot(connection: sqlite3.Connection) -> bytes:
    schema = {row[1]: row[2] for row in connection.execute("PRAGMA table_info(items)")}
    rows = [
        {"id": row[0], "value": row[1]}
        for row in connection.execute("SELECT id, value FROM items ORDER BY id")
    ]
    return _encode({"items": {"schema": schema, "rows": rows}})


def _observe_side(seed, action, mode: str) -> tuple[bytes, bytes]:
    # Each side owns a fresh private in-memory database. No filename or URI
    # is accepted, and closing destroys all state even on interruption.
    with closing(sqlite3.connect(":memory:")) as connection:
        connection.execute(_SCHEMA)
        connection.executemany("INSERT INTO items VALUES (:id, :value)", seed)
        connection.commit()
        before = _snapshot(connection)
        connection.execute("BEGIN")
        if mode != "skip":
            connection.execute(_ACTIONS[action["operation"]], action)
        if mode == "rollback":
            connection.rollback()
        else:
            connection.commit()
        after = _snapshot(connection)
        return before, after


def observe_sqlite(
    *, fixture: bytes, target_mode: str = "commit", max_json_bytes: int = _MAX_BYTES
) -> SQLiteObservation:
    """Run the approved action on independent copies of a synthetic seed.

    The fixed fixture supports items with integer IDs and text values. The
    legacy side commits the action; the target fixture can commit, skip or
    roll back the same action. Supply only reviewed synthetic fixture bytes.
    A complete missing effect is a mismatch; invalid collection raises.
    """
    if type(max_json_bytes) is not int or not 0 < max_json_bytes <= _MAX_BYTES:
        raise InvalidObservation("SQLite fixture", "Invalid observation byte limit")
    if target_mode not in ("commit", "skip", "rollback"):
        raise InvalidObservation("SQLite fixture", "Unknown target fixture mode")
    seed, action = _fixture(fixture, max_json_bytes)
    try:
        legacy = _observe_side(seed, action, "commit")
        target = _observe_side(seed, action, target_mode)
    except (sqlite3.Error, UnicodeError) as error:
        raise InvalidObservation(
            "SQLite fixture", "SQLite collection unavailable"
        ) from error
    comparison = compare_mutation(
        *legacy, *target, tables=_TABLES, max_json_bytes=max_json_bytes
    )
    document = _encode(
        {
            "schema_sha256": _digest(_SCHEMA.encode()),
            "fixture_sha256": _digest(fixture),
            "seed_sha256": _digest(_encode(seed)),
            "action_sha256": _digest(_encode(action)),
            "passed": comparison.passed,
            "observations": {
                name: {"sha256": _digest(raw), "snapshot": json.loads(raw)}
                for name, raw in zip(
                    ("legacy_before", "legacy_after", "target_before", "target_after"),
                    (*legacy, *target),
                    strict=True,
                )
            },
        }
    )
    parse_json(document, max_json_bytes=max_json_bytes, side="SQLite observation")
    return SQLiteObservation(document, comparison.passed)
