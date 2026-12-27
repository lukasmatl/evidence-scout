"""Live checkout hints for repository discovery."""

import json
import os
import re
import tomllib
from collections import Counter
from pathlib import Path

EXTENSIONS = {
    ".py": "Python",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".go": "Go",
    ".rs": "Rust",
    ".java": "Java",
    ".rb": "Ruby",
    ".cs": "C#",
    ".cpp": "C++",
    ".c": "C",
}


def _read(path: Path) -> str:
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
        return stream.read(65537).decode("utf8", errors="replace")


def _intro(text):
    paragraph = []
    for line, raw in enumerate(text.splitlines(), 1):
        if raw.lstrip().startswith(("[![", "![")):
            continue
        value = (
            re.sub(r"!?\[[^]]*\]\([^)]*\)", "", raw.strip())
            if "![" in raw
            else raw.strip()
        )
        if (
            not value
            or value.startswith(("#", "<", "[!", "![", "[badge", "==", "--", "[<"))
            or "shields.io" in value
        ):
            if paragraph:
                break
            continue
        if not paragraph:
            start = line
        paragraph.append(value)
        end = line
    if paragraph:
        return {
            "value": " ".join(paragraph)[:500],
            "path": "README.md",
            "lines": [start, end],
        }


def _counts(root):
    pending = [root]
    counts = Counter()
    remaining = 2000
    while pending:
        with os.scandir(pending.pop()) as entries:
            for entry in entries:
                if not remaining:
                    return {}, True
                remaining -= 1
                if entry.name in {
                    ".git",
                    "node_modules",
                    ".venv",
                    "dist",
                    "build",
                    "vendor",
                }:
                    continue
                if entry.is_dir(follow_symlinks=False):
                    pending.append(entry.path)
                elif entry.is_file(follow_symlinks=False):
                    suffix = Path(entry.name).suffix.lower()
                    if suffix in EXTENSIONS:
                        counts[suffix] += 1
    return dict(sorted(counts.items())), False


def repository_metadata(root: Path) -> dict:
    names = []
    descriptions = []
    signals = []
    limitations = []
    for filename, language, key, parser in [
        ("pyproject.toml", "Python", "project.description", tomllib.loads),
        ("package.json", "JavaScript", "description", json.loads),
        ("README.md", None, None, None),
    ]:
        try:
            path = root / filename
            if path.is_symlink():
                raise ValueError
            if not path.is_file():
                continue
            text = _read(path)
            if len(text.encode()) > 65536:
                limitations.append(f"{filename} exceeds byte limit")
                if parser:
                    continue
                text = text[: text.rfind("\n")] if "\n" in text else ""
            if parser is None:
                intro = _intro(text)
                if intro:
                    descriptions.append(intro)
                continue
            data = parser(text)
            project = data.get("project", {}) if language == "Python" else data
            name = project.get("name")
            if isinstance(name, str) and name.strip():
                names.append(
                    {
                        "path": filename,
                        "key": key.replace("description", "name"),
                        "value": name.strip()[:160],
                    }
                )
            package_type = "unknown"
            if language == "JavaScript":
                package_type = (
                    "monorepo" if project.get("workspaces") else "Node package"
                )
            elif language == "Python" and project:
                package_type = "Python project"
            description = project.get("description")
            signals.append(
                {"path": filename, "language": language, "package_type": package_type}
            )
            if isinstance(description, str) and description.strip():
                descriptions.append(
                    {"path": filename, "key": key, "value": description.strip()[:500]}
                )
        except (OSError, ValueError, AttributeError, RecursionError):
            limitations.append(f"Invalid or unsafe {filename}")
    try:
        counts, limited = _counts(root)
    except OSError:
        counts, limited = {}, True
    if limited:
        limitations.append("Extension counts incomplete")
    languages = sorted(
        {item["language"] for item in signals} | {EXTENSIONS[s] for s in counts}
    )
    return {
        "source": "live",
        "name": names[0]["value"] if names else "unknown",
        "names": names,
        "package_type": next(
            (
                item["package_type"]
                for item in signals
                if item["package_type"] != "unknown"
            ),
            "unknown",
        ),
        "purpose": descriptions[0]["value"] if descriptions else "unknown",
        "descriptions": descriptions,
        "conflict": len({item["value"] for item in descriptions}) > 1,
        "languages": languages or ["unknown"],
        "manifests": signals,
        "extensions": counts,
        "limitations": limitations,
    }
