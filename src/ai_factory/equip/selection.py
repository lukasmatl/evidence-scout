"""Build a portable owner proposal without publishing or installing it."""

import json
import re
import sys
from pathlib import Path

from scout_core.storage import storage_path

from ..planning.assessment import Inspection
from ..utils.diagnostics import diagnostic
from ..utils.scope import Boundaries, ScopeError
from .bundled import bundled_catalog
from .inspect_skills import inspect_skills

CHOICES = ("include", "reuse", "exclude")


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[\w][\w.-]*", value):
        raise ValueError(f"Invalid identifier: {value!r}")
    return value


def proposal(values, saved, known, workspace):
    if not isinstance(saved, dict) or saved.get("schemaVersion", 1) != 1:
        raise ValueError("Invalid selection document")
    if saved.keys() - {
        "schemaVersion",
        "workspaceId",
        "profiles",
        *CHOICES,
        "defer",
        "settings",
    }:
        raise ValueError("Unknown selection fields")
    settings = saved.get("settings", {})
    if not isinstance(settings, dict) or settings.keys() - {"scope", "agent"}:
        raise ValueError("Invalid settings")
    scope = values.get("scope", settings.get("scope", "project"))
    if scope not in ("project", "global"):
        raise ValueError("Expected project or global scope")
    choices = {}
    for key in (*CHOICES, "profiles"):
        prior = saved.get(key, [])
        if not isinstance(prior, list):
            raise ValueError(f"Invalid {key}")
        additions = values.get(key, [])
        choices[key] = sorted({identifier(item) for item in prior + additions})

    deferred = saved.get("defer", {})
    if not isinstance(deferred, dict):
        raise ValueError("Invalid defer")
    conditions = {}

    def defer(name, until):
        identifier(name)
        if not isinstance(until, str) or not until.strip():
            raise ValueError(f"Missing condition for {name}")
        if conditions.setdefault(name, until.strip()) != until.strip():
            raise ValueError(f"Contradictory conditions for {name}")

    for name, rule in deferred.items():
        defer(name, rule.get("until") if isinstance(rule, dict) else None)
    for entry in values.get("defer", []):
        name, _, until = entry.partition("=")
        defer(name, until)
    choices["defer"] = {
        name: {"until": conditions[name]} for name in sorted(conditions)
    }
    seen = set()
    for key in (*CHOICES, "defer"):
        for name in choices[key]:
            if name in seen:
                raise ValueError(f"Contradictory choices for {name}")
            if name not in known:
                raise ValueError(f"Unknown skill {name}")
            seen.add(name)

    agents = values.get("agent", [settings.get("agent", "codex")])
    if len(agents) != 1:
        raise ValueError("Select one agent")
    workspace_id = values.get("workspace-id", saved.get("workspaceId", workspace))
    return dict(
        schemaVersion=1,
        workspaceId=identifier(workspace_id),
        **choices,
        settings=dict(scope=scope, agent=identifier(agents[0])),
    )


def select_skills(values):
    workspace = values.get("workspace", ".")
    errors, skills = bundled_catalog()
    if errors:
        return errors, {}
    errors, installed = inspect_skills(workspace)
    if errors:
        return errors, {}
    return read_selection(values, skills, installed)


def read_selection(values, skills, installed):
    workspace = values.get("workspace", ".")
    try:
        with Boundaries() as stack:
            root = stack.open_workspace(workspace, depth_limit=True)
            inspection = Inspection(stack, root, [])
            saved = inspection.owner_intent("skills.selection.json")
            folder = storage_path("factory", workspace=root.path)
            parent = inspection.directory(
                folder.relative_to(root.path).parts, internal=True
            )
            if saved is None:
                if folder.exists() and (
                    not parent or parent.entry("skills.selection.json") is not None
                ):
                    raise ValueError("Cannot read saved selection")
                saved = {}
            if (
                values.get("from-selection")
                and root.entry("skills.selection.json") is not None
            ):
                from .equip_plan import document

                if saved:
                    raise ValueError("Multiple selection documents")
                saved = document(
                    root.read("skills.selection.json", 128 * 1024, single_link=True)[0]
                )
            known = {row["id"] for row in skills + installed}
            name = (
                re.sub(r"[^\w.-]", "-", Path(root.path).name).strip(".-") or "workspace"
            )
            selection = proposal(values, saved, known, name)
        if values.get("interactive") and not values.get("json"):
            selection = review(selection, known)
        return [], {"selection": selection}
    except ScopeError as error:
        return [error.diagnostic], {}
    except (OSError, ValueError) as error:
        return [diagnostic("equip-select", str(error), 2)], {}


def review(selection, known):
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise ValueError("Interactive selection requires a terminal")
    print("Available skills:", *sorted(known), file=sys.stderr)
    try:
        while True:
            print(json.dumps(selection, indent=2), file=sys.stderr)
            print(
                "Enter include/reuse/exclude ID, defer ID=condition, profiles NAME, "
                "y to confirm proposal only, or n to cancel: ",
                file=sys.stderr,
                end="",
                flush=True,
            )
            answer = input().strip()
            if answer.lower() == "y":
                return selection
            if answer.lower() in ("n", "q"):
                break
            key, _, value = answer.partition(" ")
            if key not in (*CHOICES, "profiles", "defer"):
                raise ValueError("Invalid selection action")
            selection = proposal(
                {key: [value.strip()]}, selection, known, selection["workspaceId"]
            )
    except (EOFError, KeyboardInterrupt):
        pass
    raise ValueError("Selection cancelled")
