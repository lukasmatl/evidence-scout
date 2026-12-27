"""Read-only discovery of local checkout roots."""

import os
import subprocess
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from code_scout.utils.identifiers import slugify_identifier


@dataclass(frozen=True)
class Checkout:
    path: str
    selector: str


@dataclass(frozen=True)
class Discovery:
    checkouts: tuple[Checkout, ...]
    reasons: tuple[str, ...]


def discover_repositories(
    workspace: Path, *, max_depth: int = 8, max_checkouts: int = 200
) -> Discovery:
    if max_depth < 0 or max_checkouts < 1:
        raise ValueError("Invalid discovery limits")
    found = {}
    reasons = []
    env = {
        key: value for key, value in os.environ.items() if not key.startswith("GIT_")
    }
    env["GIT_TERMINAL_PROMPT"] = "0"
    pending = [(workspace, 0)]
    while pending:
        directory, depth = pending.pop()
        relative = directory.relative_to(workspace).as_posix()
        try:
            if directory.is_symlink():
                reasons.append(f"symlink: {relative}")
                continue
            children = sorted(directory.iterdir(), reverse=True)
            for child in children:
                if child.is_symlink():
                    reasons.append(f"symlink: {child.relative_to(workspace)}")
                elif child.name == ".git":
                    if len(found) >= max_checkouts:
                        reasons.append("checkout limit")
                        pending.clear()
                        break
                    result = subprocess.run(
                        ["git", "rev-parse", "--show-toplevel"],
                        cwd=directory,
                        env=env,
                        capture_output=True,
                        timeout=5,
                        check=False,
                    )
                    if (
                        result.returncode
                        or result.stdout != os.fsencode(directory.resolve()) + b"\n"
                    ):
                        reasons.append(f"invalid checkout: {relative}")
                        continue
                    digest = sha256(os.fsencode(relative)).hexdigest()[:12]
                    name = slugify_identifier(
                        Path(relative).name or "root", fallback="repo"
                    )
                    found[relative] = Checkout(relative, f"{name}-{digest}")
                elif child.is_dir():
                    if depth >= max_depth:
                        reasons.append(f"depth limit: {child.relative_to(workspace)}")
                    else:
                        pending.append((child, depth + 1))
        except (OSError, subprocess.TimeoutExpired):
            reasons.append(f"inspection failed: {relative}")
    return Discovery(tuple(found[key] for key in sorted(found)), tuple(sorted(reasons)))
