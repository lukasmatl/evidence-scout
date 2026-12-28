"""Collect project defaults without prompting or writing files."""

import os
from dataclasses import dataclass
from json import dumps
from pathlib import Path

from scout_runner.policy import disjoint, resolve, string
from scout_runner.stories import Plan


@dataclass(frozen=True)
class SetupDraft:
    workspace: Path
    provider: str
    iterations: int
    repository: str
    skills: tuple[str, ...]
    editable: dict[str, tuple[str, ...]]
    plan: Plan
    checks: dict[str, tuple[str, ...]]
    criteria: dict[str, tuple[tuple[str, ...], ...]]
    workers: int = 1
    max_turns: int = 3
    timeout_seconds: int = 1200
    run_timeout_seconds: int = 5400


def validate_provider(name: str) -> None:
    if name not in ("codex", "claude", "dsh"):
        raise ValueError(f"Unsupported provider {name}")


def scoped_path(workspace: Path, value: str) -> Path:
    path = resolve(workspace, value, "path")
    for parts in (Path(value).parts, path.relative_to(workspace).parts):
        if {".git", ".evidence-scout", ".ralph-tui"}.intersection(parts):
            raise ValueError(f"Reserved path {value}")
    return path


def validate_skills(workspace: Path, skills: tuple[str, ...]) -> None:
    if not skills or len(set(skills)) != len(skills):
        raise ValueError("Select one or more distinct skills")
    for name in skills:
        if Path(string(name, "skill")).name != name or name == "..":
            raise ValueError(f"Invalid skill name {name}")
        file = resolve(workspace, f".agents/skills/{name}/SKILL.md", "skill")
        if not file.is_file() or not os.access(file, os.R_OK):
            raise ValueError(f"Missing or unreadable project skill {name}")


def render_verification(draft: SetupDraft) -> str:
    lines = ["schema_version = 1", "[profiles.backend.repositories.app]"]
    if not draft.checks:
        raise ValueError("Expected checks")
    for name, argv in draft.checks.items():
        if not argv:
            raise ValueError("Empty command")
        string(argv[0], "command")
        lines.extend(
            [
                "[[profiles.backend.steps]]",
                f"id = {dumps(string(name, 'check'), ensure_ascii=False)}",
                'scope = "repository"',
                'repository = "app"',
                f"argv = {dumps(argv, ensure_ascii=False)}",
            ]
        )
    return "\n".join(lines) + "\n"


def render_policy(draft: SetupDraft) -> str:
    root = draft.workspace.resolve()
    validate_provider(draft.provider)
    validate_skills(root, draft.skills)
    repo = scoped_path(root, draft.repository)
    if not repo.is_dir():
        raise ValueError("Expected repository directory")
    lines = ["version = 1", f"provider = {dumps(draft.provider)}"]
    for key in (
        "iterations",
        "workers",
        "max_turns",
        "timeout_seconds",
        "run_timeout_seconds",
    ):
        limit = getattr(draft, key)
        if type(limit) is not int or limit < (0 if key == "iterations" else 1):
            raise ValueError(f"Invalid {key}")
        lines.append(f"{key} = {limit}")
    lines.extend(
        [
            f"skills = {dumps(draft.skills, ensure_ascii=False)}",
            "[verification]",
            'policy = ".evidence-scout/scout-runner/verification.toml"',
            'profile = "backend"',
            'review = "advisory"',
            "[repositories]",
            f"app = {dumps(draft.repository, ensure_ascii=False)}",
            f"[providers.{draft.provider}]",
            f"executable = {dumps(draft.provider)}",
        ]
    )
    render_verification(draft)
    for item in draft.plan.stories:
        if item.inherited:
            continue
        story = item.id
        paths = draft.editable.get(story, ())
        criteria = draft.criteria.get(story, ())
        if len(criteria) != len(item.acceptance_criteria) or not all(criteria):
            raise ValueError(f"{story}: unmapped criterion")
        for group in criteria:
            for check in group:
                if check not in draft.checks:
                    raise ValueError(f"Unknown check {check}")
        resolved = tuple(scoped_path(root, value) for value in paths)
        disjoint(resolved, "editable")
        if not paths or any(p == repo or not p.is_relative_to(repo) for p in resolved):
            raise ValueError(f"{story}: expected editable paths below repository")
        lines.extend(
            [
                f"[stories.{dumps(string(story, 'story'), ensure_ascii=False)}]",
                f"editable = {dumps(paths, ensure_ascii=False)}",
                f"providers = [{dumps(draft.provider)}]",
                f"criteria = {dumps(criteria, ensure_ascii=False)}",
            ]
        )
    return "\n".join(lines) + "\n"
