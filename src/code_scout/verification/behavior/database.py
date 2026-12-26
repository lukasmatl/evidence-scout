"""Pure comparison of complete, keyed database snapshots.

Each JSON snapshot maps declared table names to objects containing a schema
(column name to declared type string) and rows (an array of column objects).
Schema labels must match across all four observations, including empty tables.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from code_scout.verification.behavior.comparison import (
    InvalidObservation,
    JsonValue,
    parse_json,
)

Row = dict[str, JsonValue]


@dataclass(frozen=True)
class ChangedRow:
    before: Row
    after: Row


@dataclass(frozen=True)
class TableDelta:
    table: str
    added: tuple[Row, ...]
    removed: tuple[Row, ...]
    changed: tuple[ChangedRow, ...]

    @property
    def has_effect(self) -> bool:
        return bool(self.added or self.removed or self.changed)


@dataclass(frozen=True)
class MutationComparison:
    legacy: tuple[TableDelta, ...]
    target: tuple[TableDelta, ...]
    equivalent_start: bool
    equivalent_delta: bool
    expect_noop: bool

    @property
    def passed(self) -> bool:
        has_effect = any(delta.has_effect for delta in self.legacy)
        return (
            self.equivalent_start
            and self.equivalent_delta
            and has_effect != self.expect_noop
        )


def _signature(value: JsonValue) -> tuple:
    """Hashable, sortable JSON identity, including nested type distinctions."""
    if value is None:
        return ("null",)
    if isinstance(value, bool):
        return ("boolean", value)
    if isinstance(value, (int, Decimal)):
        return ("number", value)
    if isinstance(value, str):
        return ("string", value)
    if isinstance(value, list):
        return ("array", tuple(map(_signature, value)))
    return ("object", tuple((k, _signature(v)) for k, v in sorted(value.items())))


def _index(document, tables, side):
    if not isinstance(document, dict) or document.keys() != tables.keys():
        raise InvalidObservation(side, "Snapshot must cover exactly declared tables")
    result = {}
    for table, keys in sorted(tables.items()):
        entry = document[table]
        if not isinstance(entry, dict) or entry.keys() != {"schema", "rows"}:
            raise InvalidObservation(side, f"Incomplete table: {table}")
        schema, rows = entry["schema"], entry["rows"]
        if (
            not isinstance(schema, dict)
            or not set(keys) <= schema.keys()
            or any(
                not name or not isinstance(kind, str) for name, kind in schema.items()
            )
            or not isinstance(rows, list)
        ):
            raise InvalidObservation(side, f"Invalid schema or rows: {table}")
        index = {}
        for row in rows:
            if not isinstance(row, dict) or row.keys() != schema.keys():
                raise InvalidObservation(side, f"Incomplete row: {table}")
            if any(
                row[key] is None or isinstance(row[key], (dict, list)) for key in keys
            ):
                raise InvalidObservation(side, f"Invalid composite key: {table}")
            identity = tuple(_signature(row[key]) for key in keys)
            if identity in index:
                raise InvalidObservation(side, f"Duplicate composite key: {table}")
            index[identity] = row
        result[table] = (schema, index)
    return result


def _diff(table, before, after):
    added = tuple(after[key] for key in sorted(after.keys() - before.keys()))
    removed = tuple(before[key] for key in sorted(before.keys() - after.keys()))
    changed = tuple(
        ChangedRow(before[key], after[key])
        for key in sorted(before.keys() & after.keys())
        if _signature(before[key]) != _signature(after[key])
    )
    return TableDelta(table, added, removed, changed)


def _delta_signature(delta: TableDelta) -> tuple:
    return (
        delta.table,
        tuple(map(_signature, delta.added)),
        tuple(map(_signature, delta.removed)),
        tuple((_signature(c.before), _signature(c.after)) for c in delta.changed),
    )


def compare_mutation(
    legacy_before: bytes,
    legacy_after: bytes,
    target_before: bytes,
    target_after: bytes,
    *,
    tables: dict[str, tuple[str, ...]],
    max_json_bytes: int,
    expect_noop: bool = False,
) -> MutationComparison:
    """Validate all snapshots, then compare starting rows and persisted effects.

    An expected no-op requires identical starting states and no effects on either
    side. Invalid or incomplete evidence raises InvalidObservation.
    """
    if not tables or any(
        not isinstance(table, str)
        or not table
        or not isinstance(keys, tuple)
        or not keys
        or any(not isinstance(key, str) or not key for key in keys)
        or len(set(keys)) != len(keys)
        for table, keys in tables.items()
    ):
        raise ValueError("Declare nonempty tables with unique composite key fields")
    if type(expect_noop) is not bool:
        raise ValueError("expect_noop must be boolean")
    snapshots = []
    try:
        for side, raw in (
            ("legacy before", legacy_before),
            ("legacy after", legacy_after),
            ("target before", target_before),
            ("target after", target_after),
        ):
            document = parse_json(raw, max_json_bytes=max_json_bytes, side=side)
            snapshots.append(_index(document, tables, side))
        legacy, target = [], []
        equivalent_start = True
        for table in sorted(tables):
            schema, before = snapshots[0][table]
            if any(snapshot[table][0] != schema for snapshot in snapshots[1:]):
                raise InvalidObservation("comparison", f"Incompatible schema: {table}")
            after, other_before, other_after = (
                snapshot[table][1] for snapshot in snapshots[1:]
            )
            equivalent_start &= before.keys() == other_before.keys() and all(
                _signature(row) == _signature(other_before[key])
                for key, row in before.items()
            )
            legacy.append(_diff(table, before, after))
            target.append(_diff(table, other_before, other_after))
        equivalent_delta = tuple(map(_delta_signature, legacy)) == tuple(
            map(_delta_signature, target)
        )
    except RecursionError as error:
        raise InvalidObservation("comparison", "JSON nesting too deep") from error
    return MutationComparison(
        tuple(legacy), tuple(target), equivalent_start, equivalent_delta, expect_noop
    )
