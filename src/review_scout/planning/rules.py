"""Resolve inert caller guidance against selected paths."""

import hashlib
import json
import os
import re
import stat
from fnmatch import fnmatchcase
from pathlib import Path

from code_scout.impact.git import ChangedFile

LIMIT = 65536


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate rules key")
    return result


def _strings(values):
    if not isinstance(values, list) or not values:
        raise ValueError("expected nonempty rule list")
    for value in values:
        if (
            not isinstance(value, str)
            or not value.isprintable()
            or value != value.strip()
            or not value
        ):
            raise ValueError("invalid rule string")
    if len(set(values)) != len(values):
        raise ValueError("duplicate rule value")


def _validate(rule):
    required = {"id", "revision", "globs", "criteria", "skills", "axis"}
    if not isinstance(rule, dict) or set(rule) - {"language"} != required:
        raise ValueError("invalid rule fields")
    _strings([rule["id"]])
    _strings([rule["revision"]])
    if (
        rule["axis"] not in ("spec", "standards")
        or rule.get("language", "typescript") != "typescript"
    ):
        raise ValueError("unsupported rule scope")
    _strings(rule["criteria"])
    _strings(rule["globs"])
    for glob in rule["globs"]:
        if not re.fullmatch(r"[\w./* @+-]+", glob) or any(
            part in ("", ".", "..") or ("**" in part and part != "**")
            for part in glob.split("/")
        ):
            raise ValueError("unsafe glob")
    if rule["skills"] != []:
        _strings(rule["skills"])


def load_rules(root: Path, path: Path | None) -> tuple[str | None, list[dict]]:
    if path is None:
        return None, []
    doc = read_manifest(root, path)
    if (
        not isinstance(doc, dict)
        or set(doc) != {"schema", "rules"}
        or doc["schema"] != "review-rules/1"
        or not isinstance(doc["rules"], list)
    ):
        raise ValueError("invalid rules manifest")
    rules = doc["rules"]
    for rule in rules:
        _validate(rule)
    if rules:
        _strings([rule["id"] for rule in rules])
    canonical = json.dumps(
        sorted(rules, key=lambda r: r["id"]),
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(("review-rules/1\n" + canonical).encode()).hexdigest(), rules


def _matches(path, glob):
    # Track reachable component offsets. A recursive wildcard consumes any suffix.
    parts = path.split("/")
    offsets = {0}
    for pattern in glob.split("/"):
        if not offsets:
            return False
        if pattern == "**":
            offsets = set(range(min(offsets), len(parts) + 1))
        else:
            offsets = {
                i + 1
                for i in offsets
                if i < len(parts) and fnmatchcase(parts[i], pattern)
            }
    return len(parts) in offsets


def match_rules(change: ChangedFile, rules: list[dict]) -> list[dict]:
    matches = []
    for rule in sorted(rules, key=lambda r: r["id"]):
        for side, path in (("old", change.old_path), ("new", change.new_path)):
            if not path or (
                "language" in rule
                and not path.endswith((".ts", ".tsx", ".mts", ".cts"))
            ):
                continue
            for glob in sorted(rule["globs"]):
                if _matches(path, glob):
                    matches.append(
                        dict(
                            id=rule["id"],
                            axis=rule["axis"],
                            criteria=rule["criteria"],
                            skills=rule["skills"],
                            side=side,
                            path=path,
                            glob=glob,
                            authority="guidance",
                        )
                    )
    return matches


def read_manifest(root: Path, path: Path):
    root = root.resolve()
    target = path if path.is_absolute() else root / path
    if (
        ".." in target.parts
        or not target.is_relative_to(root)
        or target.resolve() != target
        or not target.is_file()
        or target.suffix != ".json"
    ):
        raise ValueError("unsafe manifest path")
    with os.fdopen(
        os.open(target, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"
    ) as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("invalid manifest file")
        data = stream.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError("oversized manifest")
    try:
        return json.loads(data.decode(), object_pairs_hook=_unique)
    except RecursionError as exc:
        raise ValueError("nested manifest") from exc
