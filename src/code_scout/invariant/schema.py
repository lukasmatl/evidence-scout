"""Parse invariant policies independently of snapshot access."""

import json
import keyword
from dataclasses import dataclass
from pathlib import Path

from code_scout.invariant.paths import relative_path


@dataclass(frozen=True)
class Call:
    symbol: str
    argument: int


@dataclass(frozen=True)
class Rule:
    id: str
    scope: tuple[str, ...]
    sink: Call
    requires: tuple[Call, ...]


def _fields(value, location, *names):
    if not isinstance(value, dict) or set(value) != set(names):
        raise ValueError(f"{location}: expected exactly {', '.join(names)}")


def _call(value, location):
    _fields(value, location, "symbol", "argument")
    symbol = value["symbol"]
    if (
        not isinstance(symbol, str)
        or "." not in symbol
        or any(
            not part.isidentifier() or keyword.iskeyword(part)
            for part in symbol.split(".")
        )
    ):
        raise ValueError(f"{location}.symbol: expected module-qualified function")
    argument = value["argument"]
    if type(argument) is not int or argument < 0:
        raise ValueError(f"{location}.argument: expected non-negative integer")
    return Call(symbol, argument)


def parse_rules(data: dict) -> tuple[Rule, ...]:
    _fields(data, "document", "version", "rules")
    if type(data["version"]) is not int or data["version"] != 1:
        raise ValueError("Unsupported invariant version: expected integer 1")
    if not isinstance(data["rules"], list):
        raise ValueError("rules: expected array")
    rules = []
    seen = set()
    for index, item in enumerate(data["rules"]):
        at = f"rules[{index}]"
        _fields(item, at, "id", "scope", "sink", "requires")
        identifier = item["id"]
        if not isinstance(identifier, str) or not identifier.strip():
            raise ValueError(f"{at}.id: expected non-empty string")
        if identifier in seen:
            raise ValueError(f"{at}.id: duplicate ID {identifier!r}")
        seen.add(identifier)
        for field in ("scope", "requires"):
            if not isinstance(item[field], list) or not item[field]:
                raise ValueError(f"{at}.{field}: expected non-empty array")
        for i, directory in enumerate(item["scope"]):
            try:
                relative_path(directory)
            except ValueError as exc:
                raise ValueError(f"{at}.scope[{i}]: {exc}") from exc
        sink = _call(item["sink"], f"{at}.sink")
        # Every predicate must hold at the sink.
        requires = tuple(
            _call(predicate, f"{at}.requires[{i}]")
            for i, predicate in enumerate(item["requires"])
        )
        rules.append(Rule(identifier, tuple(item["scope"]), sink, requires))
    return tuple(rules)


def load_rules(path: Path) -> tuple[Rule, ...]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Invalid rules JSON at line {exc.lineno}, column {exc.colno}"
        ) from exc
    except (UnicodeError, RecursionError) as exc:
        raise ValueError(
            "Invalid rules JSON: expected UTF-8 and bounded nesting"
        ) from exc
    return parse_rules(data)
