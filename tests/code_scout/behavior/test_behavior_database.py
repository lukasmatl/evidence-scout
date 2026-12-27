import json

import pytest

from code_scout.verification.behavior.comparison import InvalidObservation
from code_scout.verification.behavior.database import compare_mutation

SCHEMA = {"tenant": "TEXT", "id": "INTEGER", "value": "JSON"}
TABLES = {"items": ("tenant", "id"), "empty": ("id",)}


def row(id, value, tenant="a"):
    return {"tenant": tenant, "id": id, "value": value}


def snapshot(*rows):
    return {
        "items": {"schema": SCHEMA.copy(), "rows": list(rows)},
        "empty": {"schema": {"id": "INTEGER"}, "rows": []},
    }


def compare(before, after, target_before, target_after, **kwargs):
    return compare_mutation(
        *(json.dumps(s).encode() for s in (before, after, target_before, target_after)),
        tables=TABLES,
        max_json_bytes=10000,
        **kwargs,
    )


def test_positive_sorted_composite_changes():
    before = snapshot(row(4, None), row(2, {"nested": [True]}), row(1, "x"))
    after = snapshot(row(3, 5), row(2, {"nested": [1]}), row(1, False, "b"))
    result = compare(
        before,
        after,
        snapshot(*reversed(before["items"]["rows"])),
        snapshot(*reversed(after["items"]["rows"])),
    )
    assert result.passed
    assert [d.table for d in result.legacy] == ["empty", "items"]
    delta = result.legacy[1]
    assert delta.added == (row(3, 5), row(1, False, "b"))
    assert delta.removed == (row(1, "x"), row(4, None))
    assert len(delta.changed) == 1
    assert delta.changed[0].before["value"]["nested"][0] is True
    assert type(delta.changed[0].after["value"]["nested"][0]) is int


def test_negative_different_nested_type_and_starting_state():
    before = snapshot(row(1, {"x": None}))
    after = snapshot(row(1, {"x": 1}))
    wrong = snapshot(row(1, {"x": True}))
    result = compare(before, after, before, wrong)
    assert not result.passed and not result.equivalent_delta
    result = compare(
        before,
        after,
        snapshot(row(2, 0), *before["items"]["rows"]),
        snapshot(row(2, 0), *after["items"]["rows"]),
    )
    assert result.equivalent_delta and not result.equivalent_start
    assert not result.passed


def test_negative_no_effect_and_positive_explicit_noop():
    before = snapshot(row(1, True), row(2, False))
    reordered = snapshot(*reversed(before["items"]["rows"]))
    assert not compare(before, reordered, reordered, before).passed
    assert compare(before, reordered, reordered, before, expect_noop=True).passed
    empty = snapshot()
    assert compare(empty, empty, empty, empty, expect_noop=True).passed
    assert not compare(empty, empty, empty, empty).passed
    assert not compare(empty, before, empty, before, expect_noop=True).passed
    assert not compare(empty, before, empty, empty).passed


@pytest.mark.parametrize("side", range(4))
@pytest.mark.parametrize(
    "problem",
    ["missing", "duplicate", "null", "schema", "incomplete", "extra", "nested-key"],
)
def test_negative_invalid_snapshot_even_for_noop(side, problem):
    inputs = [snapshot(row(1, False)) for _ in range(4)]
    invalid = inputs[side]
    if problem == "missing":
        del invalid["empty"]
    elif problem == "duplicate":
        invalid["items"]["rows"].append(row(1, True))
    elif problem == "null":
        invalid["items"]["rows"][0]["id"] = None
    elif problem == "schema":
        invalid["empty"]["schema"]["id"] = "TEXT"
    elif problem == "incomplete":
        del invalid["items"]["rows"][0]["value"]
    elif problem == "extra":
        invalid["extra"] = invalid["empty"]
    else:
        invalid["items"]["rows"][0]["id"] = [1]
    with pytest.raises(InvalidObservation):
        compare(*inputs, expect_noop=True)


def test_positive_distinct_typed_keys():
    before = snapshot(row(1, "number"), row(True, "boolean"), row("1", "string"))
    assert compare(before, snapshot(), before, snapshot()).passed


@pytest.mark.parametrize("keys", [(), ("id", "id"), ("missing",)])
def test_negative_invalid_key_declaration(keys):
    raw = json.dumps(snapshot()).encode()
    with pytest.raises(ValueError):
        compare_mutation(
            raw,
            raw,
            raw,
            raw,
            tables={"items": keys, "empty": ("id",)},
            max_json_bytes=10000,
        )
