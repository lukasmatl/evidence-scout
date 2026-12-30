"""Workspace-scoped verification storage."""

from pathlib import Path

from scout_core.storage import storage_path


def verification_path(
    workspace: Path, directory: Path | None, *children: str, create: bool = False
) -> Path:
    if directory is not None and directory.name == "verification":
        from scout_core.storage import run_directory

        runs = storage_path("scout-runner", "runs", workspace=workspace)
        if directory.parent.parent == runs:
            name = directory.parent.name
            if run_directory(workspace, name) != directory.parent:
                raise ValueError(directory)
            return storage_path(
                "scout-runner", "runs", name, "verification", *children,
                workspace=workspace, create=create,
            )
    base = storage_path("code-scout", workspace=workspace)
    relative = (
        Path("verification") if directory is None else directory.relative_to(base)
    )
    if not relative.parts or ".." in relative.parts:
        raise ValueError("Expected a directory inside the workspace Code Scout store")
    return storage_path(
        "code-scout", *relative.parts, *children, workspace=workspace, create=create
    )
