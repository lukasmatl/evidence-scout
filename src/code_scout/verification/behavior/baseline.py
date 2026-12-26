"""Capture explicitly reviewed, immutable local JSON reference bundles."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path

from code_scout.verification.behavior import load_behavior
from code_scout.verification.behavior.comparison import parse_json

MAX_BUNDLE_BYTES = 16 * 1024 * 1024


class BaselineError(ValueError):
    """A reference cannot be captured or read safely."""


@dataclass(frozen=True)
class Observation:
    scenario_id: str
    document: bytes
    fixture_sha256: str
    health: tuple[tuple[str, bool], ...]


@dataclass(frozen=True)
class Capture:
    source_revision: str
    source_content_sha256: str
    observer_sha256: str
    scenario_digest: str
    observations: tuple[Observation, ...]


@dataclass(frozen=True)
class PublishedBaseline:
    path: Path
    sha256: str
    coverage: tuple[str, ...]


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read(path: Path, limit: int) -> bytes:
    try:
        # Nonblocking open avoids waiting on a substituted FIFO.
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise BaselineError("Baseline inputs must be regular files")
            data = stream.read(limit + 1)
    except OSError as error:
        raise BaselineError(f"Cannot read baseline input: {path}") from error
    if len(data) > limit:
        raise BaselineError("Baseline byte limit exceeded")
    return data


def capture_baseline(
    workspace: Path, *, profile: str, capture: Capture, output_dir: Path
) -> PublishedBaseline:
    """Persist healthy observations from a controlled known-good source.

    The caller supplies source provenance and the reviewed observer's health
    results. Capture validates coverage and the identities of local inputs.
    Publication stages a proposal outside the workspace for manual promotion.
    """
    workspace = workspace.resolve()
    output_dir = output_dir.resolve()
    if output_dir.is_relative_to(workspace):
        raise BaselineError("Capture output must be outside the workspace")
    definition = load_behavior(workspace, profile=profile)
    if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", capture.source_revision):
        raise BaselineError("Missing or invalid source revision")
    if not re.fullmatch(r"[0-9a-f]{64}", capture.source_content_sha256):
        raise BaselineError("Missing or invalid source content identity")
    if capture.scenario_digest != definition.definition_digest:
        raise BaselineError("Scenario definition identity mismatch")
    observer = _read(workspace / definition.observer_path, MAX_BUNDLE_BYTES)
    if capture.observer_sha256 != _digest(observer):
        raise BaselineError("Observer identity mismatch")

    observations = {item.scenario_id: item for item in capture.observations}
    if len(observations) != len(capture.observations) or observations.keys() != {
        item.id for item in definition.scenarios
    }:
        raise BaselineError("Incomplete, unknown or duplicate scenario coverage")

    samples = []
    total_bytes = 0
    for scenario in sorted(definition.scenarios, key=lambda item: item.id):
        observation = observations[scenario.id]
        health = dict(observation.health)
        if (
            len(health) != len(observation.health)
            or health.keys() != {check.id for check in scenario.assertions}
            or any(value is not True for value in health.values())
        ):
            raise BaselineError(
                f"Missing, duplicate or unhealthy checks: {scenario.id}"
            )
        fixture = _read(workspace / scenario.fixture_path, MAX_BUNDLE_BYTES)
        if observation.fixture_sha256 != _digest(fixture):
            raise BaselineError(f"Fixture identity mismatch: {scenario.id}")
        parse_json(
            observation.document,
            max_json_bytes=min(definition.max_json_bytes, MAX_BUNDLE_BYTES),
            side=scenario.id,
        )
        total_bytes += len(observation.document)
        if total_bytes > MAX_BUNDLE_BYTES:
            raise BaselineError("Baseline byte limit exceeded")
        samples.append(
            {
                "scenario_id": scenario.id,
                "fixture_sha256": observation.fixture_sha256,
                "health": health,
                "document": observation.document.decode("utf-8"),
            }
        )
    bundle = json.dumps(
        {
            "schema_version": 1,
            "profile": profile,
            "source_revision": capture.source_revision,
            "source_content_sha256": capture.source_content_sha256,
            "observer_sha256": capture.observer_sha256,
            "scenario_digest": capture.scenario_digest,
            "observations": samples,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    if len(bundle) > MAX_BUNDLE_BYTES:
        raise BaselineError("Baseline byte limit exceeded")
    digest = _digest(bundle)
    output_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = output_dir / f"{digest}.json"
    _publish(path, bundle)
    return PublishedBaseline(path, digest, tuple(sorted(observations)))


def _publish(path: Path, bundle: bytes) -> None:
    """Link a fully flushed file into its final name without replacement."""
    fd, name = tempfile.mkstemp(prefix=".baseline-", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(bundle)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(temporary, path)
        except FileExistsError:
            pass
        if _read(path, MAX_BUNDLE_BYTES) != bundle:
            raise BaselineError("Published baseline digest mismatch")
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        temporary.unlink(missing_ok=True)


def read_reviewed_baseline(workspace: Path, *, profile: str) -> bytes:
    """Read only the explicit policy selection and verify its raw digest."""
    definition = load_behavior(workspace, profile=profile)
    if definition.baseline is None:
        raise BaselineError("No explicitly reviewed baseline selected")
    data = _read(workspace / definition.baseline.path, MAX_BUNDLE_BYTES)
    if _digest(data) != definition.baseline.sha256:
        raise BaselineError("Reviewed baseline digest mismatch")
    return data


def read_capture_manifest(path: Path) -> Capture:
    """Decode a controlled caller's bounded provenance and observation manifest."""
    raw = parse_json(
        _read(path, MAX_BUNDLE_BYTES),
        max_json_bytes=MAX_BUNDLE_BYTES,
        side="capture manifest",
    )
    fields = {
        "source_revision",
        "source_content_sha256",
        "observer_sha256",
        "scenario_digest",
    }
    if (
        not isinstance(raw, dict)
        or raw.keys() != fields | {"observations"}
        or any(not isinstance(raw[key], str) for key in fields)
        or not isinstance(raw["observations"], list)
    ):
        raise BaselineError("Invalid capture manifest fields")
    observations = []
    for item in raw["observations"]:
        if (
            not isinstance(item, dict)
            or item.keys() != {"scenario_id", "document", "fixture_sha256", "health"}
            or any(
                not isinstance(item[key], str)
                for key in ("scenario_id", "document", "fixture_sha256")
            )
            or not isinstance(item["health"], dict)
        ):
            raise BaselineError("Invalid capture manifest observation")
        observations.append(
            Observation(
                scenario_id=item["scenario_id"],
                document=item["document"].encode("utf-8"),
                fixture_sha256=item["fixture_sha256"],
                health=tuple(item["health"].items()),
            )
        )
    return Capture(
        source_revision=raw["source_revision"],
        source_content_sha256=raw["source_content_sha256"],
        observer_sha256=raw["observer_sha256"],
        scenario_digest=raw["scenario_digest"],
        observations=tuple(observations),
    )
