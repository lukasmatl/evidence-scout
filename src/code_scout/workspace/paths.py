"""Canonical paths for workspace-local code-scout state and artifacts."""

from __future__ import annotations

from pathlib import Path

from scout_core.storage import components, storage_path

WORKSPACE_STATE_DIRECTORY = "/".join(components("code-scout"))

CONFIG_PATH = f"{WORKSPACE_STATE_DIRECTORY}/config.yaml"
DATABASE_PATH = f"{WORKSPACE_STATE_DIRECTORY}/code-scout.db"
CACHE_DIRECTORY = f"{WORKSPACE_STATE_DIRECTORY}/cache"
LOCK_DIRECTORY = f"{WORKSPACE_STATE_DIRECTORY}/locks"
LOG_DIRECTORY = f"{WORKSPACE_STATE_DIRECTORY}/logs"
TRAJECTORY_DIRECTORY = f"{WORKSPACE_STATE_DIRECTORY}/trajectories"
FASTCONTEXT_TRAJECTORY_DIRECTORY = f"{TRAJECTORY_DIRECTORY}/fastcontext"
CODESCOUT_TRAJECTORY_DIRECTORY = f"{TRAJECTORY_DIRECTORY}/codescout"
VERIFY_TRAJECTORY_DIRECTORY = f"{TRAJECTORY_DIRECTORY}/verify"
GRAPHIFY_OUTPUT_DIRECTORY = f"{WORKSPACE_STATE_DIRECTORY}/graphify-out"
GRAPHIFY_JSON_PATH = f"{GRAPHIFY_OUTPUT_DIRECTORY}/graph.json"
GRAPHIFY_INPUT_PATH = f"{WORKSPACE_STATE_DIRECTORY}/graphify.json"

DEDE_GRAPH_PATH = f"{WORKSPACE_STATE_DIRECTORY}/dede-graph.json"

WORKSPACE_STATE_PATHS = (
    DEDE_GRAPH_PATH,
    CONFIG_PATH,
    DATABASE_PATH,
    CACHE_DIRECTORY,
    LOCK_DIRECTORY,
    LOG_DIRECTORY,
    TRAJECTORY_DIRECTORY,
    FASTCONTEXT_TRAJECTORY_DIRECTORY,
    CODESCOUT_TRAJECTORY_DIRECTORY,
    VERIFY_TRAJECTORY_DIRECTORY,
    GRAPHIFY_OUTPUT_DIRECTORY,
    GRAPHIFY_JSON_PATH,
    GRAPHIFY_INPUT_PATH,
)


def workspace_state_path(
    workspace: str | Path, relative_path: str, *, create: bool = False
) -> Path:
    """Resolve a canonical state path beneath a workspace root."""
    return storage_path(
        "code-scout",
        *Path(relative_path).relative_to(WORKSPACE_STATE_DIRECTORY).parts,
        workspace=Path(workspace),
        create=create,
    )


__all__ = [
    "CACHE_DIRECTORY",
    "CODESCOUT_TRAJECTORY_DIRECTORY",
    "CONFIG_PATH",
    "DATABASE_PATH",
    "DEDE_GRAPH_PATH",
    "FASTCONTEXT_TRAJECTORY_DIRECTORY",
    "GRAPHIFY_JSON_PATH",
    "GRAPHIFY_INPUT_PATH",
    "GRAPHIFY_OUTPUT_DIRECTORY",
    "LOCK_DIRECTORY",
    "LOG_DIRECTORY",
    "TRAJECTORY_DIRECTORY",
    "VERIFY_TRAJECTORY_DIRECTORY",
    "WORKSPACE_STATE_DIRECTORY",
    "WORKSPACE_STATE_PATHS",
    "workspace_state_path",
]
