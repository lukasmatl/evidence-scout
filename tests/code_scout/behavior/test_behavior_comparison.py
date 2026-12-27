from decimal import Decimal

import pytest

from code_scout.verification.behavior.comparison import (
    Difference,
    ExceptionRule,
    InvalidObservation,
    InvalidRule,
    TypedValue,
    compare_json,
)


def compare(expected: bytes, actual: bytes, *, limit: int = 100):
    return compare_json(expected, actual, max_json_bytes=1024, max_differences=limit)


@pytest.mark.parametrize(
    ("expected", "actual", "paths"),
    [
        (b'{"price":100}', b'{"price":125}', ["/price"]),
        (b'{"items":[1,2]}', b'{"items":[2,1]}', ["/items/0", "/items/1"]),
        (b'{"items":[1,2]}', b'{"items":[1,3]}', ["/items/1"]),
        (b'{"items":[{"x":1}]}', b'{"items":[{"x":2}]}', ["/items/0/x"]),
        (b"[1,2]", b"[1]", ["/1"]),
        (b"[1]", b"[1,2]", ["/1"]),
        (b"null", b"false", [""]),
        (b"1", b"true", [""]),
        (b"0", b"false", [""]),
        (b"1", b'"1"', [""]),
        (b"{}", b"[]", [""]),
        (b"0.123456789012345678901", b"0.123456789012345678902", [""]),
    ],
)
def test_observed_mismatch(expected, actual, paths):
    result = compare(expected, actual)
    assert not result.passed
    assert not result.truncated
    assert [difference.path for difference in result.differences] == paths


def test_reordered_object_keys_pass():
    result = compare(
        b'{"b":[{"y":true,"x":null}],"a":100}',
        b'{"a":100.0,"b":[{"x":null,"y":true}]}',
    )
    assert result.passed
    assert result.differences == ()
    assert not result.truncated


def test_typed_values_and_pointer_escaping():
    result = compare(
        b'{"z":100,"a/b~":null,"gone":null,"bool":true,"number":1.25}',
        b'{"new":null,"a/b~":false,"z":125,"bool":1,"number":1.5}',
    )
    assert result.differences == (
        Difference("/a~1b~0", TypedValue("null"), TypedValue("boolean", False)),
        Difference("/bool", TypedValue("boolean", True), TypedValue("number", 1)),
        Difference("/gone", TypedValue("null"), TypedValue("missing")),
        Difference("/new", TypedValue("missing"), TypedValue("null")),
        Difference(
            "/number",
            TypedValue("number", Decimal("1.25")),
            TypedValue("number", Decimal("1.5")),
        ),
        Difference("/z", TypedValue("number", 100), TypedValue("number", 125)),
    )
    assert compare(b'{"":1}', b'{"":2}').differences[0].path == "/"


def test_difference_limit_is_stable_and_only_truncates_if_exceeded():
    expected = b'{"b":1,"a":2}'
    actual = b'{"a":3,"b":4}'
    result = compare(expected, actual, limit=1)
    assert not result.passed
    assert result.truncated
    assert [difference.path for difference in result.differences] == ["/a"]
    assert result == compare(b'{"a":2,"b":1}', b'{"b":4,"a":3}', limit=1)
    assert not compare(expected, actual, limit=2).truncated


@pytest.mark.parametrize(
    "invalid",
    [
        b'{"a":1,"a":2}',
        b'{"nested":[{"a":1,"\\u0061":2}]}',
        b"NaN",
        b'{"value":Infinity}',
        b"[-Infinity]",
        b"1e999",
        b'{"trailing":1,}',
        b"\xff",
        b"1 2",
        b" " * 1024 + b"0",
        b"[" * 2000 + b"0" + b"]" * 2000,
    ],
)
@pytest.mark.parametrize("side", ["expected", "actual"])
def test_invalid_observation_is_distinct_from_mismatch(invalid, side):
    expected, actual = (invalid, b"0") if side == "expected" else (b"0", invalid)
    with pytest.raises(InvalidObservation) as error:
        compare(expected, actual)
    assert error.value.side == side


def test_byte_limit_is_inclusive():
    assert compare(b" " * 1023 + b"0", b"0").passed


def test_invalid_data_after_first_difference_is_rejected():
    with pytest.raises(InvalidObservation, match="duplicate object key"):
        compare(b'{"a":1}', b'{"a":2,"z":1,"z":2}', limit=1)


def test_reviewed_exceptions_preserve_bytes_and_unapproved_changes():
    expected = b'{ "timestamp": "old", "price": 100, "version": 1 }'
    actual = b'{"timestamp":"new","price":100,"version":2}'
    volatile = ExceptionRule("/timestamp", "volatile", "Clock varies")
    delta = ExceptionRule("/version", "delta", "Approved upgrade", "1", "2")
    options = dict(max_json_bytes=1024, max_differences=1)
    assert not compare_json(expected, actual, **options).passed
    result = compare_json(expected, actual, rules=(volatile, delta), **options)
    assert result.passed
    assert result.applied_paths == ("/timestamp", "/version")
    assert result.expected_bytes == expected
    assert result.actual_bytes == actual
    assert len(result.rule_digest) == 64
    assert (
        result.rule_digest
        == compare_json(
            expected, actual, rules=(delta, volatile), **options
        ).rule_digest
    )
    changed = compare_json(
        expected, actual.replace(b"100", b"125"), rules=(volatile, delta), **options
    )
    assert not changed.passed
    assert changed.differences[0].path == "/price"
    assert changed.applied_paths == result.applied_paths
    assert changed.rule_digest == result.rule_digest


@pytest.mark.parametrize(
    ("expected", "actual", "rules", "message"),
    [
        (
            b'{"t":1}',
            b'{"t":2}',
            (ExceptionRule("/t", "volatile", "Clock"),),
            "Empty comparison coverage",
        ),
        (
            b'{"t":1,"p":1}',
            b'{"p":1}',
            (ExceptionRule("/t", "volatile", "Clock"),),
            "Unused",
        ),
        (
            b'{"t":1,"p":1}',
            b'{"t":null,"p":1}',
            (ExceptionRule("/t", "volatile", "Clock"),),
            "Unused",
        ),
        (
            b'{"t":1,"p":1}',
            b'{"t":1,"p":1}',
            (ExceptionRule("/t", "volatile", "Clock"),),
            "Unused",
        ),
        (
            b'{"t":1,"p":1}',
            b'{"t":3,"p":1}',
            (ExceptionRule("/t", "delta", "Upgrade", "1", "2"),),
            "Unused",
        ),
        (
            b'{"t":1,"p":1}',
            b'{"t":true,"p":1}',
            (ExceptionRule("/t", "delta", "Upgrade", "1", "2"),),
            "Unused",
        ),
        (
            b'{"t":{},"p":1}',
            b'{"t":{"x":1},"p":1}',
            (ExceptionRule("/t", "volatile", "Clock"),),
            "Unused",
        ),
        (b"{}", b"{}", (ExceptionRule("", "volatile", "All"),), "exact"),
        (b"{}", b"{}", (ExceptionRule("/*", "volatile", "All"),), "exact"),
        (b"{}", b"{}", (ExceptionRule("/x", "volatile", "  "),), "reason"),
        (b"{}", b"{}", (ExceptionRule("/x~2", "volatile", "Clock"),), "exact"),
        (
            b"{}",
            b"{}",
            (
                ExceptionRule("/x", "volatile", "Clock"),
                ExceptionRule("/x/y", "volatile", "Clock"),
            ),
            "Overlapping",
        ),
        (
            b"{}",
            b"{}",
            (
                ExceptionRule("/x", "volatile", "Clock"),
                ExceptionRule("/x", "volatile", "Clock"),
            ),
            "Overlapping",
        ),
    ],
)
def test_invalid_exceptions(expected, actual, rules, message):
    with pytest.raises(InvalidRule, match=message):
        compare_json(
            expected, actual, rules=rules, max_json_bytes=1024, max_differences=1
        )


def test_late_rule_is_checked_after_difference_limit():
    result = compare_json(
        b'{"a":1,"b":1,"z":1}',
        b'{"a":2,"b":2,"z":2}',
        max_json_bytes=1024,
        max_differences=1,
        rules=(ExceptionRule("/z", "volatile", "Clock"),),
    )
    assert result.truncated
    assert result.applied_paths == ("/z",)
