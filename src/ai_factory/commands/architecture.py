"""Workspace-local architecture inventory and diagram export."""

import json
from html import escape
from pathlib import Path
from types import SimpleNamespace

from scout_core.files import discover_workspace_files
from scout_core.storage import storage_path

from ..utils.diagnostics import diagnostic


def scoped(root, target):
    path = root / target
    for part in path.relative_to(root).parts:
        if part == "..":
            raise ValueError("Output outside workspace")
        root /= part
        if root.is_symlink():
            raise ValueError("Linked architecture path")
    return path


def diagram(model, fmt):
    files = model["files"]
    if model["schemaVersion"] != 1 or not isinstance(files, list):
        raise ValueError("Invalid architecture model")
    labels = [escape(row["path"]) for row in files]
    if fmt == "html":
        return (
            "<!doctype html><meta charset=utf-8><title>Architecture</title><ul>"
            + "".join(f"<li>{label}</li>" for label in labels)
            + "</ul>"
        )
    rows = "".join(
        f'<text x="12" y="{24 + index * 24}">{label}</text>'
        for index, label in enumerate(labels)
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="1200" height="{32 + len(labels) * 24}">{rows}</svg>'
    )


def architecture(command, values):
    root = Path(values.get("workspace", ".")).resolve(strict=True)

    def default():
        return storage_path("factory", "architecture", workspace=root)

    try:
        if command == "architecture dependencies":
            from scout_core.config import ConfigError, resolve_config

            from ..skills.tool_prerequisites import executable, prerequisite, run_tool

            try:
                settings = resolve_config(
                    "factory", {"exclude": [], "dependencies_format": "mermaid"},
                    workspace=root,
                    flags={"dependencies_format": values["format"]}
                    if "format" in values else {},
                )
            except ConfigError as error:
                return [diagnostic("architecture-error", str(error))], {}
            fmt = settings.values["dependencies_format"]
            if fmt not in ("mermaid", "dot", "d2", "json"):
                raise ValueError("Invalid dependencies_format")
            suffix = "mmd" if fmt == "mermaid" else fmt
            target = scoped(
                root, values.get("out", default() / f"dependencies.{suffix}")
            )
            problems = prerequisite("dependency-cruiser", "version")
            if problems:
                return problems, {}
            result = run_tool(
                [executable("depcruise"), "--no-config", "--output-type", fmt, "."],
                cwd=root,
            )
            if result.returncode:
                raise ValueError("Dependency export failed")
            outputs = {target: result.stdout.decode("utf-8")}
            target.parent.mkdir(parents=True, exist_ok=True)
        elif command == "architecture generate":
            folder = scoped(root, values["out"]) if "out" in values else default()
            repo = SimpleNamespace(id="workspace", path=".")
            workspace = SimpleNamespace(
                root_path=str(root),
                repositories=(repo,),
                adr_paths=(),
                exclude_paths=(),
            )
            files = [
                dict(path=file.path, language=file.language)
                for file in discover_workspace_files(workspace)
            ]
            folder.mkdir(parents=True)
            outputs = {
                folder / "architecture.json": json.dumps(
                    dict(schemaVersion=1, files=files)
                ),
                folder / "source-map.json": json.dumps([row["path"] for row in files]),
            }
        else:
            source = (
                scoped(root, values["input"])
                if "input" in values
                else scoped(root, default() / "architecture.json")
            )
            fmt = values["format"]
            target = (
                scoped(root, values["out"])
                if "out" in values
                else default() / f"architecture.{fmt}"
            )
            outputs = {target: diagram(json.loads(source.read_text()), fmt)}
            target.parent.mkdir(parents=True, exist_ok=True)
        for path, content in outputs.items():
            with path.open("x", encoding="utf-8") as stream:
                stream.write(content)
        return [], {"writeSet": [str(path.relative_to(root)) for path in outputs]}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        return [diagnostic("architecture-error", str(error))], {}
