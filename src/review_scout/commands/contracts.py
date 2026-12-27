"""Wire contracts for deterministic review."""

from jsonschema import Draft202012Validator

DIGEST = {"type": "string", "pattern": "^[a-f0-9]{64}$", "maxLength": 64}
TEXT = {"type": "string", "minLength": 1}
OBJECT = {"type": "object"}


def record(**fields):
    return {"type": "object", "properties": fields, "required": list(fields)}


def array(item):
    return {"type": "array", "items": item}


def report(version, **fields):
    result = record(
        schema={"const": version},
        scope={"type": "object", "properties": {"id": DIGEST}},
        status={"enum": ["complete", "incomplete"]},
        coverage=record(
            required={"enum": ["complete", "unknown", "incomplete"]},
            dependencies={"enum": ["complete", "unknown", "partial", "incomplete"]},
        ),
        limitations=array(TEXT),
        **fields,
    )
    result["if"] = {"properties": {"status": {"const": "complete"}}}
    result["then"] = {
        "properties": {
            "scope": {"required": ["id"]},
            "coverage": {"properties": {"required": {"const": "complete"}}},
        }
    }
    return result


EVIDENCE = array(record(id=DIGEST))
LINE = {"type": "integer", "minimum": 1}
REFERENCE = {
    "oneOf": [
        {"not": {"required": ["path"]}, **record(id=TEXT)},
        record(
            id=TEXT, repo=TEXT, side=TEXT, path=TEXT, start=LINE, end=LINE, quote=TEXT
        ),
    ]
}
SCHEMAS = {
    "review-plan/1": report(
        "review-plan/1",
        bundles=array(record(id=DIGEST)),
        excluded_paths=array({"type": ["object", "string"]}),
    ),
    "review-context/1": report(
        "review-context/1",
        bundle_id=DIGEST,
        evidence=EVIDENCE,
        budget=record(used={"type": "integer", "minimum": 0}),
        omissions=array(record(id=TEXT, reason=TEXT)),
    ),
    "review/1": report(
        "review/1",
        execution={"enum": ["none", "retained"]},
        evidence=EVIDENCE,
        observations=array(record(ref=TEXT)),
        findings=array(record(id=TEXT, kind=TEXT, refs=array(REFERENCE))),
        rejected=array(record(reason=TEXT)),
    ),
    "review-claims/1": record(
        schema={"const": "review-claims/1"},
        scope=DIGEST,
        claims=array(
            record(
                id=TEXT,
                behavior=TEXT,
                trigger=TEXT,
                consequence=TEXT,
                next=TEXT,
                refs={"minItems": 1, **array(REFERENCE)},
            )
        ),
    ),
}


SCHEMAS["review/1"]["properties"]["investigation"] = record(
    profile=TEXT,
    model={"type": ["string", "null"]},
    locality={"enum": ["unknown", "local", "remote"]},
    status={"enum": ["complete", "incomplete"]},
    omitted=array(record(id=TEXT, reason=TEXT)),
    lead_ids=array(TEXT),
    failure={
        "enum": [None, "timeout", "invalid_response", "unavailable", "no_evidence"]
    },
)


def validate(version: str, payload: object) -> None:
    Draft202012Validator(SCHEMAS[version]).validate(payload)
