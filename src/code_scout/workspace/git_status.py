"""Local checkout observations from Git porcelain v2."""

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from scout_core.storage import generated_state


@dataclass(frozen=True)
class GitStatus:
    branch: str | None
    head: str | None
    upstream: str | None
    ahead: int | None
    behind: int | None
    staged: int
    unstaged: int
    conflicts: int
    untracked: int


def read_git_status(root: Path) -> GitStatus:
    data = subprocess.check_output(
        [
            "git",
            "--no-optional-locks",
            "status",
            "--porcelain=v2",
            "-z",
            "--branch",
            "--untracked-files=all",
            "--ignore-submodules=all",
        ],
        cwd=root,
        stderr=subprocess.DEVNULL,
        env={
            **os.environ,
            "GIT_ALLOW_PROTOCOL": "",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_NO_LAZY_FETCH": "1",
        },
    )
    headers = {}
    staged = unstaged = conflicts = untracked = 0
    records = iter(data.split(b"\0"))
    for record in records:
        kind = record[:1]
        if kind == b"#":
            key, value = record[2:].split(b" ", 1)
            headers[key] = os.fsdecode(value)
        elif kind in (b"1", b"2"):
            staged += record[2:3] != b"."
            unstaged += record[3:4] != b"."
            if kind == b"2":
                next(records)  # Original path is a separate NUL field.
        elif kind == b"u":
            conflicts += 1
        elif kind == b"?":
            untracked += int(not generated_state(os.fsdecode(record[2:])))
    ahead = behind = None
    if b"branch.ab" in headers:
        plus, minus = headers[b"branch.ab"].split()
        ahead, behind = int(plus), -int(minus)
    branch = headers[b"branch.head"]
    head = headers[b"branch.oid"]
    return GitStatus(
        None if branch == "(detached)" else branch,
        None if head == "(initial)" else head,
        headers.get(b"branch.upstream"),
        ahead,
        behind,
        staged,
        unstaged,
        conflicts,
        untracked,
    )


def checkout_state(root: Path) -> dict:
    from dataclasses import asdict
    from urllib.parse import urlsplit

    try:
        state = asdict(read_git_status(root))
    except (OSError, subprocess.SubprocessError, KeyError, ValueError):
        return {"error": "Git status unavailable"}
    state["remote"] = None
    try:
        raw = (
            subprocess.check_output(
                ["git", "--no-optional-locks", "config", "--get", "remote.origin.url"],
                cwd=root,
                stderr=subprocess.DEVNULL,
                env={
                    **os.environ,
                    "GIT_ALLOW_PROTOCOL": "",
                    "GIT_NO_LAZY_FETCH": "1",
                    "GIT_TERMINAL_PROMPT": "0",
                },
            )
            .decode()
            .strip()
        )
        if "://" not in raw:
            host, sep, path = raw.partition(":")
            if not sep or "/" in host:
                return state
            raw = f"ssh://{host}/{path}"
        url = urlsplit(raw)
        if url.hostname and url.scheme in {"https", "http", "ssh", "git"}:
            state["remote"] = {
                "host": url.hostname,
                "project": url.path.strip("/").removesuffix(".git"),
            }
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    return state
