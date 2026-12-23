"""Canonical JSON bytes used by Factory approval and publication readers."""

import json
import math
from decimal import Decimal


def canonical(value) -> str:
    if isinstance(value, dict):
        if not all(isinstance(key, str) for key in value):
            raise TypeError("JSON object keys must be strings")
        keys = sorted(value, key=lambda key: key.encode("utf-16-be", "surrogatepass"))
        return (
            "{"
            + ",".join(canonical(key) + ":" + canonical(value[key]) for key in keys)
            + "}"
        )
    if isinstance(value, list):
        return "[" + ",".join(map(canonical, value)) + "]"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        number = float(value)
        if not math.isfinite(number):
            return "null"
        if number == 0:
            return "0"
        text = repr(number)
        if 1e-6 <= abs(number) < 1e21:
            text = format(Decimal(text), "f")
            return text.rstrip("0").rstrip(".") if "." in text else text
        mantissa, exponent = text.split("e")
        return mantissa.removesuffix(".0") + "e" + f"{int(exponent):+d}"
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"), allow_nan=False)


def encode(value) -> bytes:
    return (canonical(value) + "\n").encode("ascii")


def parse_json(source: str):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("An input JSON object repeats a key.")
            result[key] = value
        return result

    def invalid_constant(value):
        raise ValueError(f"Invalid JSON constant: {value}")

    return json.loads(source, object_pairs_hook=unique, parse_constant=invalid_constant)
