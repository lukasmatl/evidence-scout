"""Retain an explicitly configured comparison against captured file identities."""

from __future__ import annotations

import json
from pathlib import Path

from code_scout.verification.behavior.baseline import MAX_BUNDLE_BYTES, _digest, _read
from code_scout.verification.behavior.gate import comparison_report, reviewed_inputs
from code_scout.verification.store import RunArtifactWriter, RunEvidenceError


def retain_report(
    writer: RunArtifactWriter,
    *,
    workspace: Path,
    profile: str,
    protected_paths: set[str],
    member_roots: dict[str, Path],
    gate_id: str,
    policy_digest: str,
    stdout: bytes,
    exit_code: int | None,
    secrets: tuple[str, ...],
) -> dict:
    definition, bundle, observer_hash, expected, _ = reviewed_inputs(
        workspace, profile=profile
    )
    files = {
        entry.path: entry.content_sha256 for entry in writer.checkpoint.workspace_files
    }

    for member in writer.checkpoint.members:
        prefix = member_roots[member.id].relative_to(workspace)
        files.update(
            {
                (prefix / entry.path).as_posix(): entry.content_sha256
                for entry in member.files
            }
        )

    def reference(path: str, data: bytes) -> dict:
        digest = _digest(data)
        if files.get(path) != digest:
            raise RunEvidenceError("behavior input does not match captured checkpoint")
        return {"path": path, "sha256": digest}

    scenario_source = reference(
        "behavior.toml", _read(workspace / "behavior.toml", MAX_BUNDLE_BYTES)
    )
    observer = reference(
        definition.observer_path,
        _read(workspace / definition.observer_path, MAX_BUNDLE_BYTES),
    )
    if (
        scenario_source["sha256"] != definition.source_digest
        or observer["sha256"] != observer_hash
    ):
        raise RunEvidenceError(
            "behavior definition or observer changed during retention"
        )
    baseline = reference(definition.baseline.path, bundle)
    required_protected = {
        "behavior.toml",
        definition.observer_path,
        definition.baseline.path,
        *(scenario.fixture_path for scenario in definition.scenarios),
    }
    if not required_protected <= protected_paths:
        raise RunEvidenceError("behavior inputs are not protected by native policy")
    actual = {}
    observations = []
    for scenario in definition.scenarios:
        data = _read(
            workspace / scenario.candidate_path,
            min(definition.max_json_bytes, MAX_BUNDLE_BYTES),
        )
        actual[scenario.id] = data
        observations.append(
            {
                "scenario_id": scenario.id,
                "fixture": reference(
                    scenario.fixture_path,
                    _read(workspace / scenario.fixture_path, MAX_BUNDLE_BYTES),
                ),
                "expected": {
                    **baseline,
                    "document_sha256": _digest(expected[scenario.id]),
                },
                "actual": reference(scenario.candidate_path, data),
            }
        )
    report = comparison_report(definition, bundle, observer_hash, expected, actual)
    # The complete canonical CLI stream is the protocol, including its newline.
    canonical = json.dumps(report, sort_keys=True, default=str).encode() + b"\n"
    if stdout != canonical or exit_code != (0 if report["passed"] else 1):
        raise RunEvidenceError("invalid or contradictory behavior report")
    for observation in observations:
        observation["passed"] = all(
            check["passed"]
            for check in report["checks"]
            if check["scenario_id"] == observation["scenario_id"]
        )
    evidence = {
        **report,
        "run_id": writer.run_id,
        "gate_id": gate_id,
        "candidate_digest": writer.checkpoint.workspace_digest,
        "policy_digest": policy_digest,
        "scenario_source_sha256": definition.source_digest,
        "observations": observations,
    }
    encoded = json.dumps(evidence, sort_keys=True, default=str).encode()
    if any(
        secret.encode() in encoded or json.dumps(secret)[1:-1].encode() in encoded
        for secret in secrets
    ):
        raise RunEvidenceError("behavior report contains a secret environment value")
    return writer.write_bytes(f"gates/{gate_id}.behavior.json", encoded)
