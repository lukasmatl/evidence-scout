"""Reviewed file-JSON behavioral scenario definitions."""

from __future__ import annotations

import hashlib
import json
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

from code_scout.core.errors import ConfigError
from code_scout.verification.behavior.comparison import (
    ExceptionRule,
    InvalidRule,
    validate_rules,
)


@dataclass(frozen=True)
class Assertion:
    id: str
    rule: str
    exceptions: tuple[ExceptionRule, ...] = ()


@dataclass(frozen=True)
class Scenario:
    id: str
    fixture_path: str
    candidate_path: str
    assertions: tuple[Assertion, ...]


@dataclass(frozen=True)
class Baseline:
    path: str
    sha256: str


@dataclass(frozen=True)
class BehaviorProfile:
    profile: str
    observer_path: str
    max_json_bytes: int
    max_differences: int
    scenarios: tuple[Scenario, ...]
    baseline: Baseline | None
    definition_digest: str
    source_digest: str


def load_behavior(workspace: Path, *, profile: str) -> BehaviorProfile:
    """Load behavior.toml relative to the workspace, without reading observations."""
    workspace = workspace.resolve()
    source_path = _path("behavior.toml", workspace)
    try:
        source = (workspace / source_path).read_bytes()
        raw = tomllib.loads(source.decode("utf-8"))
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as error:
        raise ConfigError("Invalid behavior.toml", str(error)) from error

    _fields(
        raw,
        {"schema_version", "profile", "observer_path", "limits", "scenarios"},
        {"baseline"},
    )
    if type(raw["schema_version"]) is not int or raw["schema_version"] != 1:
        raise ConfigError("Unsupported behavior schema version")
    selected = _identifier(raw["profile"])
    if selected != profile:
        raise ConfigError("Behavior profile does not match the requested profile")
    observer = _path(raw["observer_path"], workspace)
    limits = raw["limits"]
    _fields(limits, {"max_json_bytes", "max_differences"})
    max_bytes = _positive(limits["max_json_bytes"])
    max_differences = _positive(limits["max_differences"])
    scenarios = tuple(
        _scenario(item, workspace, max_bytes)
        for item in _nonempty_array(raw["scenarios"])
    )
    _unique([item.id for item in scenarios])
    _unique([check.id for item in scenarios for check in item.assertions])

    baseline = None
    if "baseline" in raw:
        pointer = raw["baseline"]
        _fields(pointer, {"path", "sha256"})
        digest = pointer["sha256"]
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ConfigError("Invalid baseline SHA-256")
        baseline = Baseline(_path(pointer["path"], workspace), digest)

    protected = {source_path, observer, *(item.fixture_path for item in scenarios)}
    if baseline:
        protected.add(baseline.path)
    protected_roots = {(workspace / path).resolve() for path in protected}
    for item in scenarios:
        candidate = (workspace / item.candidate_path).resolve()
        if any(
            candidate == path
            or candidate.is_relative_to(path)
            or path.is_relative_to(candidate)
            for path in protected_roots
        ):
            raise ConfigError("Candidate output overlaps a reviewed input")

    # The reviewed source is bound byte-for-byte by native workspace protection.
    # The semantic definition excludes the promotion pointer so a captured bundle
    # can name its scenario definition before its own digest is known.
    definition = {key: value for key, value in raw.items() if key != "baseline"}
    canonical = json.dumps(definition, sort_keys=True, separators=(",", ":"))
    return BehaviorProfile(
        selected,
        observer,
        max_bytes,
        max_differences,
        scenarios,
        baseline,
        hashlib.sha256(canonical.encode()).hexdigest(),
        hashlib.sha256(source).hexdigest(),
    )


def _scenario(raw: object, workspace: Path, max_bytes: int) -> Scenario:
    _fields(raw, {"id", "kind", "fixture_path", "candidate_path", "assertions"})
    if raw["kind"] != "file-json":
        raise ConfigError("Unsupported behavior scenario kind")
    assertions = []
    for check in _nonempty_array(raw["assertions"]):
        _fields(check, {"id", "rule"}, {"exceptions"})
        if check["rule"] != "exact-json":
            raise ConfigError("Unsupported behavior comparison rule")
        exceptions = (
            tuple(_exception(item) for item in _nonempty_array(check["exceptions"]))
            if "exceptions" in check
            else ()
        )
        try:
            validate_rules(exceptions, max_json_bytes=max_bytes)
        except InvalidRule as error:
            raise ConfigError("Invalid behavior exception", str(error)) from error
        assertions.append(
            Assertion(_identifier(check["id"]), check["rule"], exceptions)
        )
    return Scenario(
        _identifier(raw["id"]),
        _path(raw["fixture_path"], workspace),
        _path(raw["candidate_path"], workspace),
        tuple(assertions),
    )


def _exception(raw: object) -> ExceptionRule:
    _fields(raw, {"path", "kind", "reason"}, {"before", "after"})
    if any(not isinstance(value, str) for value in raw.values()):
        raise ConfigError("Behavior exception fields must be strings")
    return ExceptionRule(**raw)


def _fields(raw, required: set[str], optional: frozenset[str] | set[str] = frozenset()):
    if not isinstance(raw, dict) or not required <= raw.keys():
        raise ConfigError("Missing or invalid behavior fields", str(sorted(required)))
    if unknown := raw.keys() - required - optional:
        raise ConfigError("Unknown behavior fields", str(sorted(unknown)))


def _identifier(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(
        r"[a-z0-9]+(?:-[a-z0-9]+)*", value
    ):
        raise ConfigError("Invalid behavior identifier")
    return value


def _unique(values: list[str]) -> None:
    if len(set(values)) != len(values):
        raise ConfigError("Duplicate behavior identifier")


def _positive(value: object) -> int:
    if type(value) is not int or value <= 0:
        raise ConfigError("Behavior limits must be positive integers")
    return value


def _nonempty_array(value: object) -> list:
    if not isinstance(value, list) or not value:
        raise ConfigError("Behavior checks must be nonempty arrays")
    return value


def _path(value: object, workspace: Path) -> str:
    if (
        not isinstance(value, str)
        or not value
        or value != value.strip()
        or any(part in {"", ".", ".."} for part in value.split("/"))
        or any(char in value for char in "\\\x00*?[]")
        or PureWindowsPath(value).drive
    ):
        raise ConfigError("Invalid workspace-relative behavior path")
    try:
        resolved = (workspace / value).resolve()
    except (OSError, RuntimeError) as error:
        raise ConfigError("Cannot resolve behavior path") from error
    if not resolved.is_relative_to(workspace):
        raise ConfigError("Behavior path escapes workspace")
    return value
