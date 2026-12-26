"""Section 4 skill manifests, validated as data only."""

import json

from jsonschema import Draft202012Validator

from ..utils.scope import ScopeError


def record(fields, optional=()):
    return {
        "type": "object",
        "properties": fields,
        "required": [key for key in fields if key not in optional],
        "additionalProperties": False,
    }


def strings(item):
    return {"type": "array", "items": item, "uniqueItems": True}


TEXT = {"type": "string", "pattern": r"\S"}
IDENTIFIER = {"type": "string", "pattern": r"^[a-z0-9]+(?:[._-][a-z0-9]+)*\Z"}
NAMES = strings(IDENTIFIER)
FLAGS = {"type": "boolean"}
RELATIONS = (
    "requires",
    "recommends",
    "alternatives",
    "conflicts",
    "supersedes",
    "extends",
)
SKILL_SCHEMA = record(
    {
        "schemaVersion": {"type": "integer", "const": 1},
        "id": IDENTIFIER,
        "version": {"type": "string", "pattern": r"^\d+\.\d+\.\d+\Z"},
        "pack": IDENTIFIER,
        "title": TEXT,
        "description": TEXT,
        "capabilities": NAMES,
        "workflows": NAMES,
        "lifecycle": NAMES,
        "agents": NAMES,
        "platforms": NAMES,
        "applicability": record({"any": NAMES}),
        "prerequisites": record({"required": NAMES, "optional": NAMES}),
        "relationships": record(dict.fromkeys(RELATIONS, NAMES), optional=RELATIONS),
        "installation": record(
            {"scopes": {**strings({"enum": ["project", "global"]}), "minItems": 1}}
        ),
        "risk": record(
            dict.fromkeys(("network", "executesCommands", "writesFiles"), FLAGS)
        ),
        "maintenance": {"enum": ["low", "medium", "high"]},
    },
    optional=("platforms",),
)
_VALIDATOR = Draft202012Validator(SKILL_SCHEMA)


def validate_skill_metadata(raw: bytes, *, pack: str, name: str) -> dict:
    source = f"{pack}/{name}/skill.json"
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError) as exc:
        raise ScopeError("skill-metadata", f"{source}: {exc}") from exc
    for error in _VALIDATOR.iter_errors(data):
        path = "".join(
            f"[{key}]" if isinstance(key, int) else f".{key}"
            for key in error.absolute_path
        )
        raise ScopeError("skill-metadata", f"{source}{path}: {error.message}")
    for field, expected in (("id", name), ("pack", pack)):
        if data[field] != expected:
            raise ScopeError("skill-metadata", f"{source}.{field}: expected {expected}")
    return data
