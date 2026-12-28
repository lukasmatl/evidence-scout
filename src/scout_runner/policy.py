"""Workspace-bound runner configuration."""

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from scout_core.config import ConfigError, resolve_config


@dataclass(frozen=True)
class Scope:
    editable: tuple[Path, ...]
    providers: tuple[str, ...]
    criteria: tuple[tuple[str, ...], ...]


@dataclass(frozen=True)
class Policy:
    provider: str
    workers: int
    max_turns: int
    timeout_seconds: int
    run_timeout_seconds: int
    skills: tuple[str, ...]
    policy: Path
    profile: str
    review: str
    repositories: tuple[tuple[str, Path], ...]
    references: tuple[tuple[str, Path], ...]
    providers: tuple[tuple[str, str], ...]
    stories: tuple[tuple[str, Scope], ...]
    iterations: int = 0
    choice: dict | None = None
    sources: dict | None = None
    layers: Any = None


def table(value: Any, field: str, keys: str = "") -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{field}: expected table")
    if keys:
        for key in value.keys() - set(keys.split()):
            raise ValueError(f"{field}.{key}: unknown field")
    return value


def string(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise ValueError(f"{field}: expected nonempty string")
    return value


def array(value: Any, field: str) -> list[Any]:
    if not isinstance(value, list) or not value:
        raise ValueError(f"{field}: expected nonempty array")
    return value


def strings(value: Any, field: str) -> tuple[str, ...]:
    return tuple(
        string(item, f"{field}[{i}]") for i, item in enumerate(array(value, field))
    )


def resolve(root: Path, value: Any, field: str) -> Path:
    raw = string(value, field)
    path = Path(raw)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError(f"{field}: expected workspace-relative path without traversal")
    try:
        result = (root / path).resolve()
    except (RuntimeError, OSError) as exc:
        raise ValueError(f"{field}: {exc}") from exc
    if not result.is_relative_to(root):
        raise ValueError(f"{field}: escapes workspace")
    return result


def disjoint(paths: tuple[Path, ...], field: str) -> None:
    for i, path in enumerate(paths):
        for j, other in enumerate(paths[:i]):
            if path.is_relative_to(other) or other.is_relative_to(path):
                raise ValueError(f"{field}[{i}] overlaps {field}[{j}] ({other})")


def read_policy(workspace: Path, config: Path, *, pinned=None, **options) -> Policy:
    root = workspace.resolve()
    with resolve(root, str(config), "config").open("rb") as stream:
        data = table(
            tomllib.load(stream),
            "config",
            "version provider workers iterations max_turns timeout_seconds "
            "run_timeout_seconds "
            "skills verification repositories references providers stories",
        )

    layers = None
    if pinned is None:
        layers = runner_layers(root, data.get("iterations", 0), **options)
        data.setdefault("timeout_seconds", layers.values["timeout_seconds"])
    else:
        data["timeout_seconds"] = pinned
    iterations = data.get("iterations", 0)
    if type(iterations) is not int or iterations < 0:
        raise ValueError("iterations must be a nonnegative integer")

    def limit(key: str) -> int:
        value = data.get(key)
        if type(value) is not int or value <= 0:
            raise ValueError(f"{key}: expected positive integer")
        return value

    if limit("version") != 1:
        raise ValueError("version: expected 1")
    providers = {}
    for name, item in table(data.get("providers"), "providers").items():
        field = f"providers.{name}"
        if name not in ("codex", "claude", "dsh"):
            raise ValueError(f"{field}: unknown provider")
        executable = string(
            table(item, field, "executable").get("executable"), field + ".executable"
        )
        if "/" in executable:
            executable = str(resolve(root, executable, field + ".executable"))
        providers[name] = executable

    def provider(name: Any, field: str) -> str:
        if string(name, field) not in providers:
            raise ValueError(f"{field}: unknown provider {name}")
        return name

    def roots(key: str) -> tuple[tuple[str, Path], ...]:
        entries = table(data.get(key, {}), key)
        return tuple(
            (string(name, key), resolve(root, path, f"{key}.{name}"))
            for name, path in entries.items()
        )

    repos = roots("repositories")
    if not repos:
        raise ValueError("repositories: expected writable root")
    disjoint(tuple(path for _, path in repos), "repositories")
    stories = []
    for name, item in table(data.get("stories", {}), "stories").items():
        field = f"stories.{name}"
        story = table(item, field, "editable providers criteria")
        editable = tuple(
            resolve(root, path, f"{field}.editable[{i}]")
            for i, path in enumerate(array(story.get("editable"), field + ".editable"))
        )
        disjoint(editable, field + ".editable")
        for i, path in enumerate(editable):
            if ".evidence-scout" in path.relative_to(root).parts:
                raise ValueError(f"{field}.editable[{i}]: reserved state")
            if not any(path.is_relative_to(repo) for _, repo in repos):
                raise ValueError(f"{field}.editable[{i}]: outside repositories")
        choices = strings(story.get("providers"), field + ".providers")
        for i, choice in enumerate(choices):
            provider(choice, f"{field}.providers[{i}]")
        criteria = tuple(
            strings(row, f"{field}.criteria[{i}]")
            for i, row in enumerate(array(story.get("criteria"), field + ".criteria"))
        )
        stories.append((name, Scope(editable, choices, criteria)))
    verification = table(
        data.get("verification"), "verification", "policy profile review"
    )
    if verification.get("review") not in ("disabled", "advisory", "required"):
        raise ValueError("invalid verification.review")
    return Policy(
        provider(data.get("provider"), "provider"),
        limit("workers"),
        limit("max_turns"),
        limit("timeout_seconds"),
        limit("run_timeout_seconds"),
        strings(data.get("skills"), "skills"),
        resolve(root, verification.get("policy"), "verification.policy"),
        string(verification.get("profile"), "verification.profile"),
        string(verification.get("review"), "verification.review"),
        repos,
        roots("references"),
        tuple(providers.items()),
        tuple(stories),
        iterations,
        layers=layers,
    )


def choose(policy, plan, agent=None, model=None, variant=None):
    from dataclasses import replace

    if not any(x is not None for x in (agent, model, variant)):
        return policy
    name = agent or policy.provider
    if agent == "" or name not in dict(policy.providers):
        raise ValueError("Choose a configured agent")
    allowed = {
        "codex": {"gpt-5", "gpt-5-codex", "gpt-5.2", "gpt-5.4"},
        "claude": {"sonnet", "opus", "haiku"},
    }
    if model is not None and model not in allowed.get(name, set()):
        raise ValueError("Unsupported model")
    if variant is not None and (
        name != "codex" or variant not in ("low", "medium", "high")
    ):
        raise ValueError("Unsupported reasoning variant")
    selected = {s.id for s in plan.stories if not s.inherited}
    scopes = dict(policy.stories)
    for key in selected:
        if key not in scopes or name not in scopes[key].providers:
            raise ValueError("Agent denied by story policy")
        scopes[key] = replace(scopes[key], providers=(name,))
    return replace(
        policy,
        provider=name,
        stories=tuple(scopes.items()),
        choice=dict(agent=name, model=model, variant=variant),
    )


def launch_command(command, choice):
    if not choice:
        return command
    flags = []
    if choice["model"]:
        flags.extend(["--model", choice["model"]])
    if choice["variant"]:
        flags.extend(["-c", 'model_reasoning_effort="' + choice["variant"] + '"'])
    if choice["agent"] == "codex":
        return (*command[:-1], *flags, command[-1])
    return (*command, *flags)


def runner_layers(root, base_limit, **options):
    defaults = dict(
        timeout_seconds=1200, iterations=base_limit, agent="", model="", variant=""
    )
    try:
        settings = resolve_config(
            "scout-runner", defaults, workspace=root,
            flags={key: value for key, value in options.items() if value is not None},
        )
    except ConfigError as error:
        raise ValueError(str(error)) from None
    return settings


def resolve_job(root, plan, policy, **options):
    from dataclasses import replace

    settings = policy.layers
    if settings is None or options:
        settings = runner_layers(root, policy.iterations, **options)
    values = settings.values.copy()
    values.pop("timeout_seconds")
    limit = values.pop("iterations")
    if limit < 0:
        raise ValueError("iterations must be nonnegative")
    sources = dict(settings.provenance)
    for key in ("agent", "model", "variant", "iterations"):
        if sources[key] == "built-in":
            sources[key] = "policy/default"
        elif key != "iterations" and not values[key]:
            raise ValueError("Empty runner selection")
    selected = choose(policy, plan, **{k: v or None for k, v in values.items()})
    return replace(selected, iterations=limit, sources=sources)
