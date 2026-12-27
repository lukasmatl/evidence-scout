"""Pure, bounded comparison of complete UTF-8 JSON observations."""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Literal

JsonType = Literal["missing", "null", "boolean", "number", "string", "object", "array"]
JsonValue = (
    None | bool | int | Decimal | str | dict[str, "JsonValue"] | list["JsonValue"]
)
_MISSING = object()


class InvalidObservation(ValueError):
    """An observation could not be decoded as supported JSON."""

    def __init__(self, side: str, reason: str):
        self.side = side
        super().__init__(f"{side}: {reason}")


@dataclass(frozen=True)
class TypedValue:
    kind: JsonType
    value: JsonValue = None


@dataclass(frozen=True)
class Difference:
    path: str
    expected: TypedValue
    actual: TypedValue


class InvalidRule(ValueError):
    """The reviewed exception configuration cannot be applied safely."""


@dataclass(frozen=True)
class ExceptionRule:
    path: str
    kind: Literal["volatile", "delta"]
    reason: str
    before: str | None = None
    after: str | None = None


@dataclass(frozen=True)
class Comparison:
    differences: tuple[Difference, ...]
    truncated: bool
    rule_digest: str
    applied_paths: tuple[str, ...]
    expected_bytes: bytes = field(repr=False, compare=False)
    actual_bytes: bytes = field(repr=False, compare=False)

    @property
    def passed(self) -> bool:
        return not self.differences


def _unique_object(pairs: list[tuple[str, JsonValue]]) -> dict[str, JsonValue]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate object key")
        result[key] = value
    return dict(sorted(result.items()))


def _reject_constant(token: str) -> None:
    raise ValueError(f"nonfinite number: {token}")


def _decimal(token: str) -> Decimal:
    value = Decimal(token)
    if not value.is_finite() or not math.isfinite(value):
        raise ValueError("nonfinite number")
    return value


def parse_json(
    document: bytes, *, max_json_bytes: int, side: str = "observation"
) -> JsonValue:
    """Decode bounded JSON, retaining decimal precision for numeric comparison."""
    if type(max_json_bytes) is not int or max_json_bytes <= 0:
        raise ValueError("max_json_bytes must be a positive integer")
    if len(document) > max_json_bytes:
        raise InvalidObservation(side, "JSON byte limit exceeded")
    try:
        return json.loads(
            document.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_float=_decimal,
            parse_constant=_reject_constant,
        )
    except (ValueError, InvalidOperation, RecursionError) as error:
        raise InvalidObservation(side, str(error)) from error


def _typed(value) -> TypedValue:
    if value is _MISSING:
        return TypedValue("missing")
    if value is None:
        return TypedValue("null")
    if isinstance(value, bool):
        return TypedValue("boolean", value)
    if isinstance(value, (int, Decimal)):
        return TypedValue("number", value)
    if isinstance(value, str):
        return TypedValue("string", value)
    if isinstance(value, dict):
        return TypedValue("object", value)
    return TypedValue("array", value)


def _pointer(path: str, token: str) -> str:
    return path + "/" + token.replace("~", "~0").replace("/", "~1")


def _observations(expected, actual, path: str = "") -> Iterator[Difference]:
    left, right = _typed(expected), _typed(actual)
    if left.kind == right.kind == "object" and (expected or actual):
        for key in sorted(expected.keys() | actual.keys()):
            yield from _observations(
                expected.get(key, _MISSING),
                actual.get(key, _MISSING),
                _pointer(path, key),
            )
    elif left.kind == right.kind == "array" and (expected or actual):
        for index in range(max(len(expected), len(actual))):
            yield from _observations(
                expected[index] if index < len(expected) else _MISSING,
                actual[index] if index < len(actual) else _MISSING,
                _pointer(path, str(index)),
            )
    else:
        yield Difference(path, left, right)


def validate_rules(
    rules: tuple[ExceptionRule, ...], *, max_json_bytes: int
) -> dict[str, tuple[TypedValue, TypedValue] | None]:
    """Validate exact, non-overlapping scalar exceptions and decode delta values."""
    validated = {}
    for rule in sorted(rules, key=lambda rule: rule.path):
        path = rule.path
        if (
            not path.startswith("/")
            or re.search(r"~(?![01])", path)
            or any(char in path for char in "*?[]")
            or not rule.reason.strip()
        ):
            raise InvalidRule("Exception requires an exact non-root pointer and reason")
        if any(path == prior or path.startswith(prior + "/") for prior in validated):
            raise InvalidRule(f"Overlapping exception: {path}")
        if rule.kind == "volatile" and rule.before is None and rule.after is None:
            validated[path] = None
        elif (
            rule.kind == "delta" and rule.before is not None and rule.after is not None
        ):
            try:
                before = _typed(
                    parse_json(
                        rule.before.encode(),
                        max_json_bytes=max_json_bytes,
                        side="before",
                    )
                )
                after = _typed(
                    parse_json(
                        rule.after.encode(), max_json_bytes=max_json_bytes, side="after"
                    )
                )
            except (InvalidObservation, UnicodeError) as error:
                raise InvalidRule(f"Invalid delta at {path}: {error}") from error
            if (
                before.kind in {"object", "array"}
                or after.kind in {"object", "array"}
                or before == after
            ):
                raise InvalidRule(f"Delta requires distinct scalar values: {path}")
            validated[path] = (before, after)
        else:
            raise InvalidRule(f"Invalid exception kind or fields: {path}")
    return validated


def compare_json(
    expected: bytes,
    actual: bytes,
    *,
    max_json_bytes: int,
    max_differences: int,
    rules: tuple[ExceptionRule, ...] = (),
) -> Comparison:
    """Compare complete documents using reviewed, exact scalar exceptions."""
    if type(max_differences) is not int or max_differences <= 0:
        raise ValueError("max_differences must be a positive integer")
    validated = validate_rules(rules, max_json_bytes=max_json_bytes)
    canonical = json.dumps(
        [
            (r.path, r.kind, r.reason, r.before, r.after)
            for r in sorted(rules, key=lambda rule: rule.path)
        ],
        separators=(",", ":"),
        ensure_ascii=True,
    )
    digest = hashlib.sha256(canonical.encode()).hexdigest()
    left = parse_json(expected, max_json_bytes=max_json_bytes, side="expected")
    right = parse_json(actual, max_json_bytes=max_json_bytes, side="actual")
    differences = []
    applied = []
    covered = False
    truncated = False
    try:
        for observation in _observations(left, right):
            path, before, after = (
                observation.path,
                observation.expected,
                observation.actual,
            )
            if path in validated and before != after:
                delta = validated[path]
                if delta is None:
                    approved = before.kind == after.kind and before.kind in {
                        "boolean",
                        "number",
                        "string",
                    }
                else:
                    approved = (before, after) == delta
                if approved:
                    applied.append(path)
                    continue
            covered = True
            if before != after:
                if len(differences) < max_differences:
                    differences.append(observation)
                else:
                    truncated = True
    except RecursionError as error:
        raise InvalidObservation("comparison", "JSON nesting too deep") from error
    if unused := validated.keys() - set(applied):
        raise InvalidRule(f"Unused or inapplicable exceptions: {sorted(unused)}")
    if not covered:
        raise InvalidRule("Empty comparison coverage")
    return Comparison(
        tuple(differences), truncated, digest, tuple(applied), expected, actual
    )
