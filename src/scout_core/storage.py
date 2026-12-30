"""Shared default storage. Pass explicit overrides directly to the caller's store."""

import hashlib
import os
from pathlib import Path
from uuid import UUID

ROOT = ".evidence-scout"
TOOLS = frozenset({"code-scout", "review-scout", "factory", "scout-runner"})


OWNED = {
    "code-scout": (
        "code-scout.db",
        "code-scout.db-wal",
        "code-scout.db-shm",
        "config.yaml",
        "graphify.json",
        "graphify-out",
        "dede-graph.json",
        "verification",
        "logs",
        "trajectories",
        "locks",
        "cache",
    ),
    "factory": (
        "intent.json",
        "skills.selection.json",
        "skills.lock.json",
        "architecture",
    ),
}


def components(
    tool: str, *children: str, private_workspace: Path | None = None
) -> tuple[str, ...]:
    """Return individual names suitable for descriptor-scoped directory APIs."""
    if tool not in TOOLS:
        raise ValueError(tool)
    parts = (ROOT, tool)
    if private_workspace is not None:
        identity = hashlib.sha256(os.fsencode(private_workspace.resolve())).hexdigest()
        parts += (identity,)
    for child in children:
        if (
            not child
            or child in (".", "..")
            or "/" in child
            or "\\" in child
            or "\0" in child
        ):
            raise ValueError(child)
    return parts + children


def storage_path(
    tool: str,
    *children: str,
    workspace: Path | None = None,
    private_workspace: Path | None = None,
    create: bool = False,
) -> Path:
    """Default to user storage. Supply workspace for local state, create for writers."""
    if workspace is not None and private_workspace is not None:
        raise ValueError("Private state requires user storage")
    parts = components(tool, *children, private_workspace=private_workspace)
    path = (workspace if workspace is not None else Path.home()).resolve()
    canonical = path.joinpath(*parts[: 3 if private_workspace else 2])
    legacy = None
    if tool == "code-scout" and private_workspace is None:
        legacy = path / ".code-scout"
    elif tool == "factory" and workspace is not None:
        legacy = path / ".factory"
    elif tool == "scout-runner" and private_workspace is not None:
        legacy = path / ".local/state/scout-runner" / parts[2]
    if legacy is not None:
        for directory in (legacy, canonical):
            if directory.is_symlink() or (
                directory.exists() and not directory.is_dir()
            ):
                raise ValueError(f"Invalid store {directory}")
        if (
            legacy.exists()
            and (
                tool == "factory"
                or (tool == "code-scout" and (canonical / ".migrated").is_file())
            )
            and not any(os.path.lexists(legacy / name) for name in OWNED[tool])
        ):
            legacy = None
        if legacy is not None and legacy.exists():
            if canonical.exists() or create:
                raise ValueError(
                    f"Resolve storage before writing: migrate {legacy} to {canonical} "
                    "with the destination absent"
                )
            result = legacy
            for name in children:
                result /= name
                if result.is_symlink():
                    raise ValueError(result)
            return result
    if not create:
        for part in parts:
            path /= part
            if path.is_symlink():
                raise ValueError(path)
        return path

    flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
    descriptor = os.open(path, flags)
    try:
        for part in parts:
            try:
                os.mkdir(part, 0o700, dir_fd=descriptor)
            except FileExistsError:
                pass
            child_fd = os.open(part, flags, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child_fd
            path /= part
        return path
    finally:
        os.close(descriptor)


def run_directory(workspace: Path, run_id: str | UUID, *, create: bool = False) -> Path:
    """Resolve a canonical run UUID under the workspace."""
    name = str(run_id)
    if str(UUID(name)) != name.lower():
        raise ValueError(f"Expected a hyphenated UUID: {name}")
    if workspace.is_symlink():
        raise ValueError(workspace)
    return storage_path(
        "scout-runner", "runs", name.lower(), workspace=workspace, create=create
    )


def generated_state(path: str) -> bool:
    """Only for untracked paths. Keep configuration and policy observable."""
    parts = path.split("/")
    return any(
        name == ROOT
        and tool in TOOLS
        and child
        in {
            "cache",
            "locks",
            "logs",
            "trajectories",
            "graphify-out",
            "verification",
            "code-scout.db",
            "code-scout.db-shm",
            "code-scout.db-wal",
            "graphify.json",
        }
        for name, tool, child in zip(parts, parts[1:], parts[2:], strict=False)
    )


def initialize_workspace_directory(tool: str, workspace: Path) -> Path:
    """Ensure one tool directory exists, returning legacy state for reads only."""
    if tool not in TOOLS:
        raise ValueError(f"Unknown Scout tool {tool!r}. Choose from {sorted(TOOLS)}")
    try:
        root = workspace.resolve(strict=True)
        if not root.is_dir():
            raise ValueError(f"Choose an existing workspace directory: {workspace}")
        parent = root / ROOT
        if parent.is_symlink() or (parent.exists() and not parent.is_dir()):
            raise ValueError(f"Expected a real storage directory at {parent}")
        existing = storage_path(tool, workspace=root)
        if existing != root / ROOT / tool:
            return existing
        return storage_path(tool, workspace=root, create=True)
    except (OSError, RuntimeError) as exc:
        raise ValueError(
            f"Cannot initialize {tool} in {workspace}. Check that the workspace exists "
            f"and storage directories are writable and free of symlinks: {exc}"
        ) from exc
