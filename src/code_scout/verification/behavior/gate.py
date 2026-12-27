"""Evaluate the reviewed file-JSON scenarios as a process gate."""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from dataclasses import asdict
from pathlib import Path

from code_scout.verification.behavior import load_behavior
from code_scout.verification.behavior.baseline import (
    MAX_BUNDLE_BYTES,
    BaselineError,
    _digest,
    _read,
)
from code_scout.verification.behavior.comparison import compare_json, parse_json


def _observations(raw, definition, workspace: Path) -> dict[str, bytes]:
    if not isinstance(raw, list):
        raise BaselineError("Invalid observation list")
    scenarios = {scenario.id: scenario for scenario in definition.scenarios}
    documents = {}
    for item in raw:
        if (
            not isinstance(item, dict)
            or item.keys() != {"scenario_id", "fixture_sha256", "health", "document"}
            or not isinstance(item["scenario_id"], str)
            or not isinstance(item["document"], str)
        ):
            raise BaselineError("Invalid observation fields")
        scenario_id = item["scenario_id"]
        if scenario_id not in scenarios or scenario_id in documents:
            raise BaselineError("Unknown or duplicate scenario observation")
        scenario = scenarios[scenario_id]
        fixture = _read(workspace / scenario.fixture_path, MAX_BUNDLE_BYTES)
        if item["fixture_sha256"] != _digest(fixture):
            raise BaselineError(f"Fixture identity mismatch: {scenario_id}")
        health = item["health"]
        if (
            not isinstance(health, dict)
            or health.keys() != {check.id for check in scenario.assertions}
            or any(value is not True for value in health.values())
        ):
            raise BaselineError(f"Incomplete or unhealthy observation: {scenario_id}")
        document = item["document"].encode("utf-8")
        parse_json(document, max_json_bytes=definition.max_json_bytes, side=scenario_id)
        documents[scenario_id] = document
    if documents.keys() != scenarios.keys():
        raise BaselineError("Missing scenario observations")
    return documents


def reviewed_inputs(workspace: Path, *, profile: str):
    workspace = workspace.resolve()
    definition = load_behavior(workspace, profile=profile)
    if definition.baseline is None:
        raise BaselineError("No explicitly reviewed baseline selected")
    bundle = _read(workspace / definition.baseline.path, MAX_BUNDLE_BYTES)
    if _digest(bundle) != definition.baseline.sha256:
        raise BaselineError("Reviewed baseline digest mismatch")
    raw = parse_json(bundle, max_json_bytes=MAX_BUNDLE_BYTES, side="baseline")
    observer = workspace / definition.observer_path
    observer_hash = _digest(_read(observer, MAX_BUNDLE_BYTES))
    if (
        not isinstance(raw, dict)
        or raw.keys()
        != {
            "schema_version",
            "profile",
            "source_revision",
            "source_content_sha256",
            "observer_sha256",
            "scenario_digest",
            "observations",
        }
        or type(raw["schema_version"]) is not int
        or raw["schema_version"] != 1
        or raw["profile"] != profile
        or raw["observer_sha256"] != observer_hash
        or raw["scenario_digest"] != definition.definition_digest
        or not isinstance(raw["source_revision"], str)
        or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", raw["source_revision"])
        or not isinstance(raw["source_content_sha256"], str)
        or not re.fullmatch(r"[0-9a-f]{64}", raw["source_content_sha256"])
    ):
        raise BaselineError("Invalid reviewed baseline identity or schema")
    expected = _observations(raw["observations"], definition, workspace)

    return definition, bundle, observer_hash, expected, raw


def compare_behavior(workspace: Path, *, profile: str) -> dict:
    workspace = workspace.resolve()
    definition, bundle, observer_hash, expected, raw = reviewed_inputs(
        workspace, profile=profile
    )
    observer = workspace / definition.observer_path

    # The protected Python observer reports its actual health and document bytes.
    # A successful process alone cannot establish a passing observation.
    with tempfile.TemporaryFile() as output:
        try:
            process = subprocess.run(
                [sys.executable, str(observer)],
                cwd=workspace,
                stdout=output,
                stderr=subprocess.DEVNULL,
                timeout=30,
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            raise BaselineError("Observer timed out") from error
        if process.returncode:
            raise BaselineError(f"Observer exited {process.returncode}")
        output.seek(0)
        observed = parse_json(
            output.read(MAX_BUNDLE_BYTES + 1),
            max_json_bytes=MAX_BUNDLE_BYTES,
            side="observer",
        )
    if not isinstance(observed, dict) or observed.keys() != {"observations"}:
        raise BaselineError("Invalid observer result")
    # Revalidate the baseline fixture identities after the observer finishes.
    _observations(raw["observations"], definition, workspace)
    actual = _observations(observed["observations"], definition, workspace)
    if _digest(_read(observer, MAX_BUNDLE_BYTES)) != observer_hash:
        raise BaselineError("Observer changed during comparison")
    for scenario in sorted(definition.scenarios, key=lambda item: item.id):
        if actual[scenario.id] != _read(
            workspace / scenario.candidate_path,
            min(definition.max_json_bytes, MAX_BUNDLE_BYTES),
        ):
            raise BaselineError(
                f"Observer document contradicts candidate: {scenario.id}"
            )
    return comparison_report(definition, bundle, observer_hash, expected, actual)


def comparison_report(definition, bundle, observer_hash, expected, actual):
    checks = []
    for scenario in sorted(definition.scenarios, key=lambda item: item.id):
        for check in sorted(scenario.assertions, key=lambda item: item.id):
            comparison = compare_json(
                expected[scenario.id],
                actual[scenario.id],
                max_json_bytes=definition.max_json_bytes,
                max_differences=definition.max_differences,
                rules=check.exceptions,
            )
            checks.append(
                {
                    "scenario_id": scenario.id,
                    "assertion_id": check.id,
                    "passed": comparison.passed,
                    "differences": [asdict(item) for item in comparison.differences],
                    "truncated": comparison.truncated,
                    "rule_digest": comparison.rule_digest,
                    "applied_paths": comparison.applied_paths,
                }
            )
    return {
        "schema_version": 1,
        "profile": definition.profile,
        "baseline_sha256": _digest(bundle),
        "observer_sha256": observer_hash,
        "scenario_digest": definition.definition_digest,
        "passed": all(check["passed"] for check in checks),
        "checks": checks,
    }
