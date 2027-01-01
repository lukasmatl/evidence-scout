"""Locate project storage without creating directories."""

import json
from pathlib import Path

from code_scout.workspace.repo_walk import discover_repositories

from ..utils.scope import DEFAULT_CENTER


def project_paths(workspace=None):
    start = Path(workspace or ".").absolute()
    if (start / "workspace.json").is_file() and (start / "factory.yaml").is_file():
        project = (
            start.parent.parent
            if start.name == "factory" and start.parent.name == ".evidence-scout"
            else start.parent
        )
        return project, start
    for root in (start, *start.parents):
        managed = root / DEFAULT_CENTER
        if managed.exists() or managed.is_symlink():
            return root, managed
        if (root / ".git").exists() or (root / ".evidence-scout").exists():
            break
        if workspace:
            return start, start / DEFAULT_CENTER
    else:
        root = start
    shared = root.parent / DEFAULT_CENTER
    if (
        not workspace
        and (root / ".git").exists()
        and not shared.parent.is_symlink()
        and not shared.is_symlink()
    ):
        try:
            manifest = json.loads((shared / "workspace.json").read_bytes())
            if any(row["path"] == root.name for row in manifest["repositories"]):
                return root.parent, shared
        except (OSError, ValueError, TypeError, KeyError):
            pass
    return root, root / DEFAULT_CENTER


def setup_offer(root: Path):
    try:
        discovery = discover_repositories(root)
    except OSError as error:
        return dict(layout="manual", checkouts=[], selected=[], center=None, diagnostics=[str(error)])
    checkouts = [root / checkout.path for checkout in discovery.checkouts]
    selected = checkouts
    destination = root
    if root in checkouts:
        selected = [root]
        layout = "checkout"
    elif discovery.reasons or not checkouts:
        selected = []
        layout = "manual"
    elif len(checkouts) == 1:
        destination = checkouts[0]
        layout = "checkout"
    else:
        layout = "shared"
    return {
        "layout": layout,
        "checkouts": list(map(str, checkouts)),
        "selected": list(map(str, selected)),
        "center": str(destination / DEFAULT_CENTER) if selected else None,
        "diagnostics": list(discovery.reasons),
    }
