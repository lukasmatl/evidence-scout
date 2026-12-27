"""Exact Git citations, preserving line terminators."""

import re
from pathlib import Path

from code_scout.impact.git import ChangedFile, read_selected_blob


def excerpt(root: Path, change: ChangedFile, side: str, start: int, end: int) -> dict:
    if side not in ("old", "new"):
        raise ValueError("invalid side")
    path = change.old_path if side == "old" else change.new_path
    if not path:
        raise ValueError("missing side")
    if re.search(r"(?i)(^|[/._-])(secrets?|credentials?|env|tokens?)([/._-]|$)", path):
        raise ValueError("secret path")
    if not path.endswith((".ts", ".tsx", ".mts", ".cts")):
        raise ValueError("unsupported language")
    data = read_selected_blob(root, change, side)
    if change.binary or b"\0" in data:
        raise ValueError("binary source")
    try:
        source = data.decode("utf8")
    except UnicodeError as error:
        raise ValueError("unsupported encoding") from error
    if re.search(
        r"(?i)BEGIN .*PRIVATE KEY|"
        r"(?:password|token|secret|api[_-]?key)\s*[:=]\s*['\"]",
        source,
    ):
        raise ValueError("secret content")
    lines = re.findall(r"[^\n]*\n|[^\n]+$", source)
    if (
        type(start) is not int
        or type(end) is not int
        or not 1 <= start <= end <= len(lines)
    ):
        raise ValueError("invalid range")
    return dict(
        path=path,
        side=side,
        start=start,
        end=end,
        quote="".join(lines[start - 1 : end]),
    )
