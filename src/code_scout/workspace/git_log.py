"""Live local history, independent of retained evidence."""

import os
import subprocess
from pathlib import Path


def read_git_log(
    root: Path, *, tip="HEAD", base=None, paths=(), limit=20, max_paths=100
):
    """Return newest first-parent changes in base..tip, including either rename side."""
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Expected 1–100 commits")
    if type(max_paths) is not int or not 1 <= max_paths <= 100:
        raise ValueError("Expected 1–100 paths")
    if isinstance(paths, str):
        paths = (paths,)
    selected = set(paths)
    for path in selected:
        if not (root / path).resolve().is_relative_to(root.resolve()):
            raise ValueError("Path outside checkout")
        if path.startswith(("-", "/", ":")) or set(path.split("/")) & {"", ".", ".."}:
            raise ValueError("Expected literal checkout-relative path")

    def git(*args):
        return subprocess.check_output(
            ["git", "--no-optional-locks", "--no-replace-objects", *args],
            cwd=root,
            stderr=subprocess.DEVNULL,
            env={
                **os.environ,
                "GIT_ALLOW_PROTOCOL": "",
                "GIT_NO_LAZY_FETCH": "1",
                "GIT_TERMINAL_PROMPT": "0",
            },
        ).decode(errors="surrogateescape")

    def resolve(ref):
        if not ref or ref.startswith("-") or ":" in ref or "@{" in ref:
            raise ValueError("Invalid commit endpoint")
        try:
            return git(
                "rev-parse", "--verify", "--end-of-options", ref + "^{commit}"
            ).strip()
        except subprocess.CalledProcessError:
            raise ValueError("Unknown commit endpoint") from None

    end = resolve(tip)
    start = resolve(base) if base is not None else None
    shallow = git("rev-parse", "--is-shallow-repository").strip() == "true"
    history = git(
        "rev-list",
        "--first-parent",
        f"--max-count={limit + 1}",
        f"{start}..{end}" if start else end,
        "--",
    ).splitlines()
    commits = []
    for oid in history[:limit]:
        parents = git("cat-file", "commit", oid).split("\n\n", 1)[0].splitlines()
        parent = next(
            (line[7:] for line in parents if line.startswith("parent ")), None
        )
        if (
            parent
            and shallow
            and not git("rev-list", "--parents", "-1", oid).strip().count(" ")
        ):
            break
        fields = iter(
            git(
                "diff-tree",
                "--root",
                "--no-commit-id",
                "-r",
                "-M",
                "--name-status",
                "-z",
                *([parent] if parent else []),
                oid,
                "--",
            ).split("\0")
        )
        changes = []
        for status in fields:
            if not status:
                break
            names = [next(fields)]
            if status.startswith(("R", "C")):
                names.append(next(fields))
            if not selected or any(
                name == p or name.startswith(p + "/")
                for name in names
                for p in selected
            ):
                changes.append({"status": status, "paths": names})
        if changes:
            date, _, subject = git(
                "show", "-s", "--format=%cI%x00%s", oid, "--"
            ).rstrip("\n").partition("\0")
            commits.append(
                {
                    "id": oid,
                    "date": date,
                    "subject": subject,
                    "changes": changes[:max_paths],
                    "paths_truncated": len(changes) > max_paths,
                }
            )
    return {
        "source": "live-git",
        "tip": end,
        "base": start,
        "shallow": shallow,
        "truncated": len(history) > limit,
        "commits": commits,
    }
