"""Native Ralph plan admission."""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter
from hashlib import sha256
from pathlib import Path
from types import MappingProxyType


class _Pairs(list):
    """Keep object keys until their full path is known."""


def _freeze(value, path):
    if isinstance(value, _Pairs):
        fields = {}
        for key, item in value:
            child = (
                f"{path}.{key}" if key.isidentifier() else f"{path}[{json.dumps(key)}]"
            )
            if key in fields:
                raise ValueError(f"{child}: duplicate key")
            fields[key] = _freeze(item, child)
        return MappingProxyType(fields)
    if isinstance(value, list):
        return tuple(_freeze(item, f"{path}[{i}]") for i, item in enumerate(value))
    return value


def _require(condition, path, expected):
    if not condition:
        raise ValueError(f"{path}: expected {expected}")


def _text(value, path):
    _require(isinstance(value, str) and value.strip(), path, "nonempty string")
    return value


def _strings(value, path):
    _require(isinstance(value, tuple), path, "array")
    return tuple(_text(item, f"{path}[{i}]") for i, item in enumerate(value))


@dataclass(frozen=True)
class Story:
    id: str
    title: str
    description: str
    acceptance_criteria: tuple[str, ...]
    priority: int
    inherited: bool
    notes: str
    depends_on: tuple[str, ...]
    fields: Mapping[str, object]


@dataclass(frozen=True)
class Plan:
    name: str
    stories: tuple[Story, ...]
    fields: Mapping[str, object]
    source_hash: str
    task_range: str | None = None

    def verified_count(self, accepted: frozenset[str]) -> int:
        return sum(s.id in accepted and not s.inherited for s in self.stories)

    def ready(
        self, accepted: frozenset[str], blocked: frozenset[str]
    ) -> tuple[Story, ...]:
        completed = accepted.union(s.id for s in self.stories if s.inherited)
        eligible = (
            story
            for story in self.stories
            if story.id not in completed
            and story.id not in blocked
            and completed.issuperset(story.depends_on)
        )
        return tuple(sorted(eligible, key=lambda story: story.priority))


def parse_plan(source: bytes) -> Plan:
    root = _freeze(json.loads(source.decode("utf-8"), object_pairs_hook=_Pairs), "$")
    _require(isinstance(root, Mapping), "$", "object")
    name = _text(root.get("name"), "$.name")
    for key in ("description", "branchName"):
        _require(isinstance(root.get(key, ""), str), f"$.{key}", "string")
    rows = root.get("userStories")
    _require(isinstance(rows, tuple) and rows, "$.userStories", "nonempty array")
    stories = []
    seen = set()
    for index, row in enumerate(rows):
        path = f"$.userStories[{index}]"
        _require(isinstance(row, Mapping), path, "object")
        story_id = _text(row.get("id"), f"{path}.id")
        if story_id in seen:
            raise ValueError(f"{path}.id: duplicate ID {story_id!r}")
        seen.add(story_id)
        title = _text(row.get("title"), f"{path}.title")
        description = _text(row.get("description"), f"{path}.description")
        criteria = _strings(row.get("acceptanceCriteria"), f"{path}.acceptanceCriteria")
        _require(criteria, f"{path}.acceptanceCriteria", "nonempty array")
        priority = row.get("priority")
        _require(
            type(priority) is int and priority > 0,
            f"{path}.priority",
            "positive integer",
        )
        inherited = row.get("passes")
        _require(type(inherited) is bool, f"{path}.passes", "boolean")
        notes = row.get("notes", "")
        _require(isinstance(notes, str), f"{path}.notes", "string")
        dependencies = _strings(row.get("dependsOn", ()), f"{path}.dependsOn")
        stories.append(
            Story(
                story_id,
                title,
                description,
                criteria,
                priority,
                inherited,
                notes,
                dependencies,
                row,
            )
        )
    graph = {story.id: story.depends_on for story in stories}
    positions = {story.id: i for i, story in enumerate(stories)}
    for i, story in enumerate(stories):
        for j, parent in enumerate(story.depends_on):
            if parent not in graph:
                raise ValueError(
                    f"userStories[{i}].dependsOn[{j}]: missing dependency {parent}"
                )
    try:
        TopologicalSorter(graph).prepare()
    except CycleError as error:
        cycle = error.args[1]
        child, parent = cycle[-1], cycle[-2]
        edge = graph[child].index(parent)
        path = f"userStories[{positions[child]}].dependsOn[{edge}]"
        raise ValueError(f"{path}: cycle {' -> '.join(reversed(cycle))}") from error
    return Plan(name, tuple(stories), root, sha256(source).hexdigest())


def read_plan(path: Path) -> Plan:
    return parse_plan(path.read_bytes())


def select_range(plan: Plan, span: str | None) -> Plan:
    import re
    from dataclasses import replace

    if span is None:
        return plan
    size = len(plan.stories)
    if not re.fullmatch(r"[0-9]*-[0-9]*", span) or span == "-":
        raise ValueError("use --task-range N-M, N- or -M")
    first, last = span.split("-")
    start, end = int(first or 1), int(last or size)
    if not 1 <= start <= end <= size:
        raise ValueError(f"--task-range {span} must be ascending within 1-{size}")
    selected = plan.stories[start - 1 : end]
    stories = tuple(s for s in plan.stories if s.inherited or s in selected)
    available = {s.id for s in stories}
    for story in selected:
        for parent in story.depends_on:
            if not story.inherited and parent not in available:
                raise ValueError(
                    f"{story.id} requires excluded {parent}, expand --task-range"
                )
    return replace(plan, stories=stories, task_range=span)


def summarize_prd(path: Path) -> dict:
    """List configuration targets in PRD order with zero-based criterion indices."""
    stories = read_plan(path).stories
    targets = [
        {
            "id": story.id,
            "title": story.title,
            "criteria": [
                {"index": index, "text": text}
                for index, text in enumerate(story.acceptance_criteria)
            ],
        }
        for story in stories
        if not story.inherited
    ]
    return {
        "total": len(stories),
        "passed": len(stories) - len(targets),
        "open": len(targets),
        "open_stories": targets,
    }
