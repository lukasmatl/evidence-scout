"""Render the JSON tracker subset of Handlebars without evaluating story data."""

import re
from pathlib import Path

from scout_runner.policy import resolve

_TOKEN = re.compile(r"{{(.*?)}}", re.DOTALL)


def load_template(root: Path):
    for base in (
        root / ".evidence-scout/scout-runner",
        Path.home() / ".config/scout-runner",
    ):
        path = resolve(base, "templates/json.hbs", "template")
        if path.is_file():
            return path.read_text(encoding="utf-8")
    return Path(__file__).with_name("json.hbs").read_text(encoding="utf-8")


def render_template(template, context):
    parts = _TOKEN.split(template)
    output = []
    active = [True]
    for index, part in enumerate(parts):
        if index % 2 == 0:
            if active[-1]:
                output.append(part)
            continue
        tag = part.strip()
        if tag.startswith("!--") and tag.endswith("--"):
            continue
        if tag.startswith("#if ") and tag[4:] in context:
            active.append(active[-1] and bool(context[tag[4:]]))
        elif tag == "else" and len(active) > 1:
            active[-1] = active[-2] and not active[-1]
        elif tag == "/if" and len(active) > 1:
            active.pop()
        elif tag in context:
            if active[-1]:
                output.append(str(context[tag]))
        else:
            raise ValueError(f"unsupported prompt tag: {tag}")
    if len(active) != 1:
        raise ValueError("unclosed prompt conditional")
    return "".join(output).strip()


def instructions(story, scope, template, plan, accepted):
    project = progress = ""
    if plan:
        project = f"{plan.name}\n{plan.fields.get('description', '')}".strip()
        progress = "\n".join(
            f"- {s.id} {s.title} ({'inherited' if s.inherited else 'accepted'})"
            for s in plan.stories
            if s.inherited or s.id in accepted
        )
    return render_template(
        template,
        {
            "prdContent": project,
            "taskId": story.id,
            "taskTitle": story.title,
            "taskDescription": story.description,
            "acceptanceCriteria": "\n".join(
                f"- {text} [gates: {', '.join(gates)}]"
                for text, gates in zip(
                    story.acceptance_criteria, scope.criteria, strict=True
                )
            ),
            "notes": story.notes,
            "dependsOn": ", ".join(story.depends_on),
            "recentProgress": progress,
            "config.autoCommit": False,
        },
    )
