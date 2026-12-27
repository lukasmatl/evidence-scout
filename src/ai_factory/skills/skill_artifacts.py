"""Validate historical artifact records against the pinned LStack schema."""

import json
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

from ..resources.asset_store import AssetError, verify_assets
from ..utils.serialization import parse_json
from .skill_input import keyed, read_bytes, require_input, sha256

ARTIFACT_SCHEMA = "assets/schemas/artifact-v1.schema.json"


def artifact_digest(record):
    payload = {
        key: value
        for key, value in record.items()
        if key not in {"digest", "approval", "state"}
    }
    return sha256(
        json.dumps(
            payload,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        ).encode()
    )


def schema_diagnostic(error):
    path = "".join(
        "/" + str(part).replace("~", "~0").replace("/", "~1")
        for part in error.absolute_path
    )
    messages = {
        "enum": "must be equal to one of the allowed values",
        "const": "must be equal to constant",
        "anyOf": "must match a schema in anyOf",
        "type": f"must be {error.validator_value}",
        "format": f'must match format "{error.validator_value}"',
        "pattern": f'must match pattern "{error.validator_value}"',
    }
    message = messages.get(error.validator, error.message)
    if error.validator == "required":
        missing = next(
            key for key in error.validator_value if key not in error.instance
        )
        message = f"must have required property '{missing}'"
    return f"{path} {message}"


def artifact_validator():
    try:
        schema = json.loads(verify_assets()[ARTIFACT_SCHEMA])
    except AssetError as exc:
        if "digest-mismatch" in exc.code or "pin" in exc.code:
            raise ValueError("pin") from exc
        raise
    return Draft202012Validator(schema, format_checker=FormatChecker())


def validate_history(paths, validator=None):
    require_input(paths, "Expected a revision history")
    if validator is None:
        validator = artifact_validator()
    previous = None
    for index, name in enumerate(paths, 1):
        path = Path(name)
        record = parse_json(read_bytes(path).decode("utf-8"))
        error = next(validator.iter_errors(record), None)
        if error is not None:
            raise ValueError(f"{path}: {schema_diagnostic(error)}")
        require_input(
            path.stem == record["id"] and record["revision"] == index,
            f"{path}: wrong ID or revision",
        )
        require_input(
            record["supersedes"] == (previous["digest"] if previous else None)
            and (previous is None or previous["id"] == record["id"]),
            f"{path}: broken supersession",
        )
        require_input(
            sha256(read_bytes(path.with_suffix(".md"))) == record["markdown_digest"]
            and artifact_digest(record) == record["digest"],
            f"{path}: content digest mismatch",
        )
        approval = record["approval"]
        require_input(
            not approval
            or (
                approval["digest"] == record["digest"]
                and (
                    record["kind"] != "decision"
                    or approval["actor"] == record["content"]["decision_maker"]
                )
            ),
            f"{path}: approval mismatch",
        )
        validate_content(record)
        previous = record
    return previous


def validate_content(record):
    kind, content = record["kind"], record["content"]
    if kind == "specification":
        keyed(content["requirements"], lambda row: row["id"])
    if kind == "criterion_map":
        keyed(content["entries"], lambda row: row["criterion_id"])
    if kind == "kpi_observation":
        window = content["window"]
        require_input(window["start"] <= window["end"], "Reversed metric window")
        require_input(
            content["value"] is None or content["denominator"] is not None,
            "Observed metric requires denominator",
        )
    if kind == "acceptance":
        criteria = keyed(content["criteria"], lambda row: row["criterion_id"])
        for row in criteria.values():
            require_input(
                set(row["receipt_ids"]) <= set(content["receipt_ids"]),
                "Criterion references undeclared receipt",
            )
            require_input(
                (row["status"] == "unobserved") == (row["observation"] is None),
                "Criterion observation mismatch",
            )
        require_input(
            content["decision"] != "accepted"
            or (
                not content["unresolved_gaps"]
                and all(row["status"] == "met" for row in criteria.values())
            ),
            "Acceptance has unresolved criteria or gaps",
        )
    if kind == "report":
        validate_report(content, record["schema_version"])


def validate_report(content, version):
    start, end = content["period"]["start"], content["period"]["end"]
    require_input(start <= end, "Reversed reporting period")
    if version == 1:
        return
    sources = keyed(content["evidence"], lambda row: row["reference"])
    for source in sources.values():
        observed = source["freshness"]
        require_input(
            observed is None or observed <= end, "Observation after reporting period"
        )
        expected = (
            "unobserved"
            if observed is None
            else ("stale" if observed < start else "current")
        )
        require_input(
            expected == source["status"]
            and (observed is None) == (source["observation"] is None),
            "Inconsistent observation or freshness",
        )
        require_input(
            expected != "unobserved"
            or source["reference"] in content["missing_signals"],
            "Missing signal omitted from report",
        )
    for item in content["delivery"]:
        refs = item["references"]
        require_input(set(refs) <= sources.keys(), "Unknown delivery evidence")
        require_input(
            item["status"] != "accepted"
            or any(
                sources[ref]["source_type"] == "acceptance"
                and sources[ref]["status"] == "current"
                for ref in refs
            ),
            "Accepted delivery requires current acceptance evidence",
        )


def validate_artifact(paths, related_paths=()):
    validator = artifact_validator()
    record = validate_history([Path(path).absolute() for path in paths], validator)
    if record["kind"] == "acceptance":
        validate_acceptance(
            record, [validate_history(group, validator) for group in related_paths]
        )
    return record


def validate_acceptance(record, related):
    by_digest = keyed(related, lambda item: item["digest"])
    content = record["content"]

    def lookup(digest, kind):
        target = by_digest.get(digest)
        require_input(
            target and target["kind"] == kind, f"Missing {kind} for digest {digest}"
        )
        return target

    story = lookup(content["story_digest"], "story")["content"]
    spec = lookup(content["spec_digest"], "specification")
    mapping = lookup(content["criterion_map_digest"], "criterion_map")
    require_input(
        mapping["state"] == spec["state"] == "approved"
        and story["spec_id"] == spec["id"]
        and story["spec_digest"] == spec["digest"]
        and all(
            mapping["content"][key] == content[key]
            for key in ("story_digest", "spec_digest")
        ),
        "Approved input identity mismatch",
    )
    requirements = keyed(spec["content"]["requirements"], lambda row: row["id"])
    refs = story["requirements"]
    require_input(set(refs) <= requirements.keys(), "Unknown story requirement")
    supported = {
        criterion for ref in refs for criterion in requirements[ref]["criteria"]
    }
    entries = keyed(mapping["content"]["entries"], lambda row: row["criterion_id"])
    outcomes = keyed(content["criteria"], lambda row: row["criterion_id"])
    require_input(
        set(story["criteria"]) == entries.keys() == outcomes.keys()
        and entries.keys() <= supported,
        "Criterion coverage mismatch",
    )
    receipts = {}
    for item in related:
        if item["kind"] != "receipt_reference":
            continue
        receipt = item["content"]
        steps = receipts.setdefault(receipt["run_id"], {})
        key = (receipt["gate_id"], receipt["scope"])
        require_input(key not in steps, "Duplicate receipt step")
        steps[key] = receipt
    require_input(set(content["receipt_ids"]) <= receipts.keys(), "Unknown receipt")
    for key, entry in entries.items():
        criterion = lookup(entry["criterion_digest"], "criterion")
        require_input(
            criterion["id"] == key
            and all(
                entry[field] == criterion["content"][field]
                for field in (
                    "gate",
                    "review_requirement",
                    "success_rule",
                    "evidence_type",
                )
            ),
            "Criterion mapping drift",
        )
        row = outcomes[key]
        if row["status"] != "met":
            continue
        require_input(row["review"], "Criterion review missing")
        gate, runs = entry["gate"], row["receipt_ids"]
        require_input(not gate or runs, "Mapped gate receipt missing")
        for run in runs:
            steps = receipts[run]
            observations = (
                [steps.get((gate["id"], gate["scope"]))] if gate else steps.values()
            )
            require_input(
                all(
                    receipt
                    and receipt["applicable"] is True
                    and receipt["outcome"] == "passed"
                    and receipt["observation"]
                    and all(
                        receipt[field] == content[field]
                        for field in ("candidate", "policy_digest")
                    )
                    for receipt in observations
                ),
                "Inapplicable criterion receipt",
            )
