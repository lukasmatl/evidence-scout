"""Reviewed Ralph backlog preview and create-only export."""

import json
import os
import re
from pathlib import Path

from ..utils.scope import Boundaries, identity, relative
from ..utils.serialization import parse_json
from .skill_artifacts import artifact_validator, validate_history
from .skill_input import keyed, read_bytes, require_input, sha256


def encode(value):
    return (
        json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    ).encode()


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def object_row(value):
    require_input(isinstance(value, dict), "Expected an object")
    return value


def rows(value):
    require_input(isinstance(value, list), "Expected an array of objects")
    return [object_row(row) for row in value]


def strings(value):
    require_input(
        isinstance(value, list) and all(nonempty(item) for item in value),
        "Expected an array of nonempty strings",
    )
    return value


def criterion_text(entry):
    return (
        f"{entry['criterion_id']}: {entry['observable_requirement']} "
        f"{entry['success_rule']}"
    )


def criterion_entries(value):
    entries = []
    fields = (
        "story_id",
        "criterion_id",
        "criterion_digest",
        "observable_requirement",
        "success_rule",
        "evidence_type",
        "review_requirement",
    )
    for row in rows(value):
        require_input(
            all(nonempty(row.get(field)) for field in fields)
            and re.fullmatch(r"[a-f0-9]{64}", row["criterion_digest"]),
            "Invalid criterion entry",
        )
        gate = row.get("gate")
        require_input(
            "gate" in row
            and (
                gate is None
                or isinstance(gate, dict)
                and nonempty(gate.get("id"))
                and nonempty(gate.get("scope"))
            ),
            "Invalid gate mapping",
        )
        entries.append(
            {
                **{field: row[field] for field in fields},
                "gate": gate,
                "requirements": strings(row.get("requirements")),
            }
        )
    return entries


def preview_tickets(path):
    plan = object_row(parse_json(read_bytes(path).decode("utf-8")))
    root = Path(path).absolute().parent.resolve()
    validator = artifact_validator()

    def approved(value, kind):
        paths = []
        with Boundaries() as boundaries:
            directory = boundaries.open_workspace(root)
            for name in strings(value):
                parts = relative(name)
                require_input(parts, "Expected artifact file")
                parent = boundaries.descend(directory, parts[:-1])
                parent.read(parts[-1], 256 * 1024, single_link=True)
                paths.append(parent.path / parts[-1])
            record = validate_history(paths, validator)
            directory.check()
        require_input(
            record["kind"] == kind and record["state"] == "approved",
            f"Expected approved {kind}",
        )
        return record

    spec = approved(plan.get("spec"), "specification")
    require_input(
        isinstance(plan.get("criteria"), list), "Expected criterion histories"
    )
    criteria = keyed(
        [approved(history, "criterion") for history in plan["criteria"]],
        lambda row: row["id"],
    )
    parents = {}
    for requirement in spec["content"]["requirements"]:
        for identifier in requirement["criteria"]:
            parents.setdefault(identifier, []).append(requirement["id"])
    require_input(parents.keys() == criteria.keys(), "Spec criterion coverage mismatch")

    stories = rows(plan.get("stories"))
    for story in stories:
        require_input(
            all(nonempty(story.get(key)) for key in ("id", "title", "description")),
            "Invalid story identity or description",
        )
        strings(story.get("dependsOn"))
        strings(story.get("criteria"))
    by_id = keyed(stories, lambda story: story["id"])
    # Iterative depth-first traversal also handles long dependency chains.
    ready = set()
    visiting = set()
    for story in stories:
        stack = [(story["id"], False)]
        while stack:
            identifier, leaving = stack.pop()
            if leaving:
                visiting.remove(identifier)
                ready.add(identifier)
                continue
            require_input(
                identifier not in visiting, f"Cyclic dependency for {identifier}"
            )
            if identifier in ready:
                continue
            visiting.add(identifier)
            stack.append((identifier, True))
            for dependency in reversed(by_id[identifier]["dependsOn"]):
                require_input(
                    dependency in by_id,
                    f"Dangling dependency for {identifier}: {dependency}",
                )
                stack.append((dependency, False))

    entries = []
    assigned = set()
    user_stories = []
    for index, story in enumerate(stories, 1):
        acceptance = []
        for identifier in story["criteria"]:
            require_input(
                identifier in criteria and identifier not in assigned,
                f"Duplicate or unknown assignment: {identifier}",
            )
            assigned.add(identifier)
            record = criteria[identifier]
            entry = {
                "story_id": story["id"],
                "requirements": parents[identifier],
                "criterion_id": identifier,
                "criterion_digest": record["digest"],
                **record["content"],
            }
            entries.append(entry)
            acceptance.append(criterion_text(entry))
        require_input(acceptance, f"Story without criterion: {story['id']}")
        user_stories.append(
            {
                "id": story["id"],
                "title": story["title"],
                "description": story["description"],
                "acceptanceCriteria": acceptance,
                "priority": index,
                "passes": False,
                "notes": "",
                "dependsOn": story["dependsOn"],
            }
        )
    require_input(assigned == criteria.keys(), "Unassigned spec criterion")
    prd = {"name": spec["content"]["title"], "userStories": user_stories}
    mapping = {
        "spec_id": spec["id"],
        "spec_digest": spec["digest"],
        "prd_sha256": sha256(encode(prd)),
        "entries": entries,
    }
    return {"prd": prd, "mapping": mapping, "digest": sha256(encode(mapping))}


def export_tickets(plan, approval_path, output):
    preview = preview_tickets(plan)
    approval = object_row(parse_json(read_bytes(approval_path).decode("utf-8")))
    require_input(
        approval.get("decision") == "approve"
        and nonempty(approval.get("actor"))
        and approval.get("digest") == preview["digest"],
        "Export approval mismatch",
    )
    files = {
        "criterion-map.json": encode({**preview["mapping"], "approval": approval}),
        "prd.json": encode(preview["prd"]),
    }
    destination = Path(output).absolute()
    with Boundaries() as boundaries:
        parent = boundaries.open_workspace(destination.parent.resolve())
        require_input(
            parent.entry(destination.name) is None,
            "Output already occupied; inspect existing export before retrying",
        )
        parent.mkdir(destination.name)
        try:
            directory = boundaries.directory(parent, destination.name)
            written = {}
            try:
                for name, data in files.items():
                    fd = os.open(
                        name,
                        os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                        0o644,
                        dir_fd=directory.fd,
                    )
                    with os.fdopen(fd, "wb") as stream:
                        written[name] = identity(os.fstat(stream.fileno()))
                        stream.write(data)
                        stream.flush()
                        os.fsync(stream.fileno())
                    directory.check()
                for name, data in files.items():
                    actual, info = directory.read(name, len(data), single_link=True)
                    require_input(
                        actual == data and identity(info) == written[name],
                        "Export file changed",
                    )
                require_input(
                    set(directory.list_names()) == files.keys(),
                    "Unexpected export files",
                )
                os.fsync(directory.fd)
                os.fsync(parent.fd)
            except (OSError, ValueError):
                # Remove only effects whose identity is still demonstrable.
                directory.check()
                require_input(
                    set(directory.list_names()) == written.keys(),
                    "Unexpected export files",
                )
                for name, expected in written.items():
                    info = directory.entry(name)
                    require_input(
                        info is not None and identity(info) == expected,
                        "Export file changed",
                    )
                for name in written:
                    os.unlink(name, dir_fd=directory.fd)
                directory.check()
                os.rmdir(destination.name, dir_fd=parent.fd)
                os.fsync(parent.fd)
                raise
        except (OSError, ValueError) as exc:
            raise ValueError(
                f"Export failed; inspect output before retrying: {exc}"
            ) from exc
