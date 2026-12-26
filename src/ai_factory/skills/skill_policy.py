"""Read admitted Scout policy bindings without executing gate commands."""

import re
import tomllib

from .skill_input import require_input, sha256


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def strings(value):
    require_input(
        isinstance(value, list) and all(map(nonempty, value)),
        "Expected an array of nonempty strings",
    )
    return value


def policy_steps(source, profile):
    require_input(
        re.fullmatch(r"[\w-]+", profile)
        and '"""' not in source
        and "'''" not in source,
        "Unsupported policy profile syntax",
    )
    try:
        document = tomllib.loads(source)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError("Invalid or duplicate policy step field") from exc
    profiles = document.get("profiles")
    selected = profiles.get(profile) if isinstance(profiles, dict) else None
    tables = selected.get("steps") if isinstance(selected, dict) else None
    require_input(
        isinstance(tables, list) and tables, "Policy has no supported profile steps"
    )
    steps = []
    for step in tables:
        require_input(isinstance(step, dict), "Invalid policy step")
        identifier, scope = step.get("id"), step.get("scope")
        required = step.get("required", True)
        require_input(
            nonempty(identifier)
            and scope in ("repository", "workspace")
            and isinstance(required, bool),
            "Invalid policy step",
        )
        repository = step.get("repository")
        require_input(
            scope != "repository" or nonempty(repository), "Missing policy repository"
        )
        repositories = (
            [repository] if scope == "repository" else strings(step.get("repositories"))
        )
        argv = strings(step.get("argv"))
        require_input(repositories and argv, "Empty policy gate binding")
        steps.append(
            dict(
                id=identifier,
                scope=scope,
                required=required,
                repositories=repositories,
                argv=argv,
                **(
                    {"behavior_report": True}
                    if step.get("behavior_report") is True
                    else {}
                ),
            )
        )
    return steps


def pinned_policy_steps(raw, digest, profile):
    require_input(sha256(raw) == digest, "Policy changed")
    return policy_steps(raw.decode("utf-8"), profile)
