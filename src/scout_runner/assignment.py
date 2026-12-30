"""Bound implementation context before provider launch."""

import json
from hashlib import sha256
from pathlib import Path

from scout_runner.policy import Policy, resolve
from scout_runner.prompt import instructions, load_template
from scout_runner.stories import Plan, Story


def render_assignment(
    story: Story,
    policy: Policy,
    skill_root: Path,
    protected: tuple[Path, ...],
    *,
    session_id: str,
    change_id: str,
    remaining_turns: int,
    remaining_seconds: int,
    max_bytes: int,
    repair: dict | None = None,
    plan: Plan | None = None,
    accepted=(),
    template: str | None = None,
) -> bytes:
    scope = dict(policy.stories)[story.id]
    skills = []
    for name in policy.skills:
        if Path(name).name != name or name == "..":
            raise ValueError(f"invalid skill: {name}")
        path = resolve(skill_root, f"{name}/SKILL.md", "skill")
        try:
            body = path.read_bytes()
        except OSError as exc:
            raise ValueError(f"required skill unavailable: {path}") from exc
        skills.append(
            dict(
                source=str(path),
                sha256=sha256(body).hexdigest(),
                content=body.decode("utf-8"),
            )
        )
    packet = dict(
        instructions=instructions(
            story,
            scope,
            template
            if template is not None
            else load_template(skill_root.parent.parent),
            plan,
            accepted,
        ),
        task=dict(
            depends_on=story.depends_on,
            id=story.id,
            title=story.title,
            description=story.description,
            notes=story.notes,
        ),
        skills=skills,
        editable=list(map(str, scope.editable)),
        protected=list(
            map(str, (*protected, policy.policy, *dict(policy.references).values()))
        ),
        criteria=[
            dict(text=text, sha256=sha256(text.encode()).hexdigest(), gates=gates)
            for text, gates in zip(
                story.acceptance_criteria, scope.criteria, strict=True
            )
        ],
        session_id=session_id,
        change_id=change_id,
        remaining_turns=remaining_turns,
        remaining_seconds=remaining_seconds,
        constraints=(
            "Reserve verification time. Never begin or finish Scout attempts, "
            "edit PRD or policy, stage, commit, reset or claim acceptance."
        ),
    )

    def encode(value):
        return json.dumps(value, ensure_ascii=False, sort_keys=True).encode()

    window = None
    if repair:
        packet["repair"] = repair.copy()
        window = packet["repair"].pop("task_window", None)

    def serialize():
        return encode(dict(packet, inputs_sha256=sha256(encode(packet)).hexdigest()))

    omitted = {}
    symbols = []
    packet["impact"] = dict(omitted=omitted, changed_symbols=symbols)
    if not window:
        omitted["task_window"] = "no retained verification"
        omitted["graph"] = "no retained verification"
    else:
        packet["impact"]["task_window"] = repair["scoped_delta"]
        for member in window["members"]:
            root = Path(member["repository_root"])
            if root not in dict(policy.repositories).values():
                omitted["repository"] = "outside policy"
                continue
            if not member.get("changed_symbols"):
                omitted[str(root)] = "no retained symbols"
            for symbol in member.get("changed_symbols", ()):
                if len(symbols) >= 32:
                    omitted["symbols"] = "item limit"
                    break
                try:
                    path = (root / symbol["path"]).resolve()
                except (OSError, RuntimeError, ValueError):
                    omitted["symbols"] = "invalid path"
                    continue
                if (
                    path in protected
                    or not path.is_relative_to(root)
                    or not any(path.is_relative_to(base) for base in scope.editable)
                ):
                    omitted["symbols"] = "outside scope"
                    continue
                symbols.append(dict(path=str(path), name=symbol["name"]))
    result = serialize()
    if window and (len(result) > max_bytes or len(encode(packet["impact"])) > 8192):
        packet["impact"] = dict(
            omitted={"task_window": "byte limit", "graph": "byte limit"}
        )
        result = serialize()
    if len(result) > max_bytes:
        raise ValueError("mandatory assignment exceeds byte limit")
    return result
