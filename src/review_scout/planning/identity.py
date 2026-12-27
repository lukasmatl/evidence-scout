"""Pass immutable selection data only. Lists encode order, sets encode membership."""

import hashlib
import json

_PRESENTATION = {
    "root",
    "workspace",
    "checkout_root",
    "timestamp",
    "budget",
    "max_characters",
}


def _encode(value: object) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _normalize(value: object) -> object:
    if isinstance(value, dict):
        return {
            key: _normalize(item)
            for key, item in value.items()
            if key not in _PRESENTATION
        }
    if isinstance(value, (set, frozenset)):
        return sorted(map(_normalize, value), key=_encode)
    if isinstance(value, (list, tuple)):
        return list(map(_normalize, value))
    return value


def identity(kind: str, inputs: dict) -> str:
    if kind not in {"scope", "bundle", "change", "evidence", "finding"}:
        raise ValueError("Unknown identity kind")
    payload = {"algorithm": "review-id/1", "kind": kind, "inputs": _normalize(inputs)}
    return hashlib.sha256(_encode(payload).encode("utf-8")).hexdigest()
