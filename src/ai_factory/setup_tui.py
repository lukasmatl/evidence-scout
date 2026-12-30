"""Optional Textual front end for sequential setup questions."""

from dataclasses import dataclass

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import VerticalScroll
from textual.widgets import Button, Input, OptionList, Static
from textual.widgets.option_list import Option


@dataclass(frozen=True)
class Choice:
    label: str
    description: str = ""
    detected: bool = False
    unavailable: str = ""


@dataclass(frozen=True)
class Step:
    heading: str
    guidance: str
    question: str
    choices: tuple[Choice, ...] = ()
    default: str = ""


class SetupWizard(App[tuple[str, ...]]):
    BINDINGS = [
        ("escape", "back"),
        Binding("ctrl+c", "quit_setup", priority=True),
    ]
    CSS = """
    Screen { border: round $accent; }
    VerticalScroll { padding: 0 1; }
    #heading { color: $accent; text-style: bold; }
    #question { text-style: bold; margin: 1 0; }
    OptionList { height: 1fr; min-height: 6; }
    OptionList:focus, Input:focus { border: heavy $accent; }
    #hint { height: auto; }
    """

    def __init__(self, steps: list[Step]):
        super().__init__()
        if not steps:
            raise ValueError("At least one step is required")
        self.steps = steps
        self.index = 0
        self.answers = [step.default for step in steps]
        self.digits = ""

    def compose(self) -> ComposeResult:
        with VerticalScroll():
            yield Static(id="heading")
            yield Static(id="guide", markup=False)
            yield Static(id="question", markup=False)
            yield OptionList()
            yield Input()
            yield Button("Back")
        yield Static(id="hint")

    def on_mount(self):
        self.screen.border_title = "Scout Setup Wizard"
        self.show_step()

    def show_step(self):
        step = self.steps[self.index]
        self.query_one("#heading", Static).update(
            Text(f"Step {self.index + 1}/{len(self.steps)}  ·  {step.heading}")
        )
        self.query_one("#guide", Static).update(step.guidance)
        self.query_one("#question", Static).update(step.question)
        menu = self.query_one(OptionList)
        field = self.query_one(Input)
        menu.display = bool(step.choices)
        field.display = not menu.display
        self.digits = ""
        if step.choices:
            menu.clear_options()
            selected = None
            for number, choice in enumerate(step.choices, 1):
                line = Text(f"{number}. {choice.label}")
                if choice.detected:
                    line.append(" (detected)")
                if choice.label == step.default:
                    line.append(" (default)")
                if choice.unavailable:
                    line.append(f" (unavailable — {choice.unavailable})")
                elif choice.label == self.answers[self.index]:
                    selected = number - 1
                if choice.description:
                    line.append(f"  {choice.description}", style="dim")
                menu.add_option(Option(line, disabled=bool(choice.unavailable)))
            if selected is not None:
                menu.highlighted = selected
            elif menu.highlighted is None and not step.choices[0].unavailable:
                menu.highlighted = 0
            menu.focus()
        else:
            field.value = self.answers[self.index]
            field.focus()
        self.hints()

    def hints(self, status=""):
        prefix = "↑↓ or number · " if self.steps[self.index].choices else ""
        self.query_one("#hint", Static).update(
            Text(
                f"{status}{prefix}Enter accept · Tab/Shift+Tab focus "
                "· Esc back · Ctrl+C cancel"
            )
        )

    def on_key(self, event):
        if isinstance(self.focused, OptionList):
            if event.key in ("up", "down"):
                self.digits = ""
                self.hints()
            elif event.key.isdecimal():
                event.stop()
                self.digits = (self.digits + event.key)[-10:]
                self.hints(f"Choice {self.digits} · ")
            elif event.key == "backspace":
                self.digits = self.digits[:-1]
                self.hints(f"Choice {self.digits} · " if self.digits else "")

    def on_option_list_option_selected(self, event):
        choices = self.steps[self.index].choices
        number = int(self.digits) if self.digits else event.option_index + 1
        self.digits = ""
        if not 1 <= number <= len(choices):
            self.hints("Invalid choice · ")
            return
        choice = choices[number - 1]
        if choice.unavailable:
            self.hints(f"Unavailable — {choice.unavailable} · ")
            return
        self.advance(choice.label)

    def on_input_submitted(self, event):
        self.advance(event.value)

    def advance(self, value):
        self.answers[self.index] = value
        if self.index + 1 == len(self.steps):
            self.exit(tuple(self.answers))
        else:
            self.index += 1
            self.show_step()

    def on_button_pressed(self):
        self.action_back()

    def action_back(self):
        if not self.index:
            self.action_quit_setup()
            return
        if not self.steps[self.index].choices:
            self.answers[self.index] = self.query_one(Input).value
        self.index -= 1
        self.show_step()

    def action_quit_setup(self):
        self.exit()


class WorkspaceWizard(SetupWizard):
    runner = "scout-runner"
    review = "Review native defaults"
    proceed = "Continue"
    manual = "Enter path"
    defer = "Defer Runner"

    def __init__(self, session, later=None, *, dry_run=False):
        self.dry_run = dry_run
        self.session = session
        self.explicit = session.choice("prd")
        self.later = later
        self.selected = set()
        self.root = None
        super().__init__(
            [
                Step(
                    "Workspace",
                    "",
                    "Workspace directory",
                    default=str(session.choice("workspace")),
                )
            ]
        )

    def push(self, step):
        self.steps[self.index + 1 :] = [step]
        self.answers[self.index + 1 :] = [step.default]
        super().advance(self.answers[self.index])

    def tools(self):
        options = [Choice(self.review), Choice(self.proceed)]
        for name, item in self.items.items():
            mark = "✓" if name in self.selected else "○"
            options.append(
                Choice(
                    name,
                    f"{mark} {item['source']} {item['path']} "
                    + " ".join(item["diagnostics"]),
                )
            )
        step = Step(
            "Tools", str(self.root), "Toggle tools (✓ selected)", tuple(options)
        )
        if not self.index:
            self.steps.append(step)
            self.answers.append("")
            super().advance(str(self.root))
        else:
            self.steps[1] = step
            self.show_step()

    def advance(self, value):
        from pathlib import Path

        from scout_runner.setup import scoped_path

        try:
            if self.steps[self.index].heading == "Review":
                if value == "Cancel":
                    self.session.cancel()
                    self.exit()
                elif value == "Edit":
                    self.session.plan = None
                    self.index = 1
                    self.tools()
                elif value == "Apply" and not self.dry_run:
                    self.save()
                return
            if not self.index:
                if not value.strip():
                    raise ValueError("Enter a workspace")
                root = Path(value).expanduser().resolve(strict=True)
                self.session.edit("workspace", root)
                self.items = self.session.planner(
                    root, runner_only=self.session.runner_only
                )
                if root != self.root:
                    self.selected = set(self.items)
                self.root = root
                self.answers[0] = value
                self.tools()
                return
            if self.index == 1:
                if value in self.items:
                    if self.session.runner_only:
                        raise ValueError("Runner is required")
                    self.selected.symmetric_difference_update([value])
                    if self.runner not in self.selected:
                        self.session.defer("prd")
                        self.session.edit("runner-draft", None)
                    self.answers[1] = value
                    self.tools()
                    return
                self.fast = value == self.review
                for key in ("verification", "staged-policy", "staged-skills"):
                    self.session.edit(key, None)
                if self.runner in self.selected:
                    explicit = self.explicit
                    if explicit:
                        self.check(explicit)
                        return
                    folder = scoped_path(self.root, "tasks")
                    paths = [folder / "prd.json", *sorted(folder.glob("prd_*.json"))]
                    choices = [Choice(self.manual)]
                    if not self.session.runner_only:
                        choices.append(Choice(self.defer))
                    for path in paths:
                        if path.exists():
                            label = str(path.relative_to(self.root))
                            try:
                                choices.append(Choice(label, self.counts(label)))
                            except (ValueError, OSError) as error:
                                choices.append(Choice(label, unavailable=str(error)))
                    self.push(
                        Step(
                            "Runner",
                            "Select a local JSON PRD",
                            "Task file",
                            tuple(choices),
                        )
                    )
                    return
            elif self.steps[self.index].heading == "Confirm PRD":
                self.agent_settings()
                return
            elif self.steps[self.index].heading == "Ralph":
                if value == "Import":
                    self.provider, self.limit = self.imported
                else:
                    self.provider, self.limit = self.native
                self.agents()
                return
            elif self.steps[self.index].heading == "Agent" and value != self.defer:
                self.session.edit("provider", value)
                self.push(
                    Step(
                        "Iterations",
                        value,
                        "Maximum iterations (0 unlimited)",
                        default=str(self.limit),
                    )
                )
                return
            elif self.steps[self.index].heading == "Iterations":
                if not value.isdecimal():
                    raise ValueError("Enter a nonnegative integer")
                limit = int(value)
                self.session.edit("iterations", limit)
                provider = self.session.choice("provider")
                self.push(
                    Step(
                        "Effective settings",
                        f"{provider} · {limit or 'unlimited'} iterations",
                        "Use these Runner settings?",
                        (Choice(self.proceed),),
                    )
                )
                return
            elif self.index == 2 or value == self.defer:
                if value == self.manual:
                    self.push(Step("Manual", str(self.root), "Relative PRD path"))
                    return
                if value == self.defer:
                    self.selected.discard(self.runner)
                    self.session.defer("prd")
                    self.session.edit("runner-draft", None)
                else:
                    self.check(value)
                    return
            elif self.steps[self.index].heading == "Manual":
                self.check(value)
                return
            heading = self.steps[self.index].heading
            if heading == "Effective settings" and not self.fast:
                self.push(self.skill_step())
                return
            if heading == "Project skills":
                from scout_runner.project_skills import project_skills

                self.session.edit("verification", None)
                self.session.edit("staged-policy", None)
                if value == "Refresh":
                    self.steps[self.index] = self.skill_step()
                    self.show_step()
                    return
                if value == "Back":
                    self.action_back()
                    return
                if value == "Cancel":
                    self.action_quit_setup()
                    return
                staged = ()
                if value == "Stage engineering pack":
                    staged, _ = project_skills(self.root)
                    self.session.edit("skills", staged)
                elif value == "Defer skills":
                    self.session.defer("skills")
                else:
                    self.session.edit("skills", (value.removeprefix("Use local "),))
                self.session.edit("staged-skills", staged)
                if (
                    value != "Defer skills"
                    and self.runner in self.selected
                    and self.session.choice("prd")
                ):
                    from scout_runner.setup import validate_skills
                    from scout_runner.stories import read_plan

                    if not staged:
                        validate_skills(self.root, self.session.choice("skills"))
                    plan = read_plan(scoped_path(self.root, self.session.choice("prd")))
                    self.plan = plan
                    self.pending = [
                        story.id for story in plan.stories if not story.inherited
                    ]
                    self.push(
                        Step(
                            "Repository",
                            str(self.root),
                            "Relative repository directory",
                            default=".",
                        )
                    )
                    return
            elif heading == "Repository":
                self.repo = scoped_path(self.root, value)
                if not self.repo.is_dir():
                    raise ValueError("Expected repository directory")
                self.session.edit("repository", value)
                self.editable = {}
                if self.next_scope():
                    return
            elif heading == "Editable paths":
                import shlex

                from scout_runner.policy import disjoint

                items = tuple(shlex.split(value))
                paths = tuple(scoped_path(self.repo, item) for item in items)
                if not paths or self.repo in paths:
                    raise ValueError("Choose paths below the repository")
                disjoint(paths, "editable")
                self.editable[self.steps[self.index].guidance] = items
                remaining = [key for key in self.pending if key not in self.editable]
                if remaining:
                    self.push(
                        Step(
                            "Reuse paths",
                            " ".join(remaining),
                            "IDs to reuse these paths (blank skips)",
                        )
                    )
                    return
                if self.next_scope():
                    return
            elif heading == "Reuse paths":
                targets = value.split()
                if not set(targets) <= set(self.steps[self.index].guidance.split()):
                    raise ValueError("Choose listed IDs")
                source = self.steps[self.index - 1].guidance
                self.editable.update(dict.fromkeys(targets, self.editable[source]))
                if self.next_scope():
                    return
            elif heading == "Verification":
                import shlex

                if value == "defer":
                    self.session.defer("verification")
                    self.session.defer("staged-policy")
                    self.session.edit("runner-draft", None)
                else:
                    parts = shlex.split(value)
                    checks = self.checks.copy()
                    if parts[:1] == ["+"]:
                        if len(parts) < 3 or not parts[2].strip():
                            raise ValueError("Expected + ID command [args]")
                        if parts[1] in checks or not parts[1].strip():
                            raise ValueError("Choose a unique check ID")
                        checks[parts[1]] = tuple(parts[2:])
                        parts = parts[1:2]
                    if not parts or not set(parts) <= checks.keys():
                        raise ValueError("Select known checks")
                    rows = self.rows + [tuple(parts)]
                    if len(rows) < len(self.questions):
                        self.checks = checks
                        self.rows = rows
                        self.mapping_step()
                        return
                    self.validate_mapping(checks, rows)
            if not self.selected:
                raise ValueError("Select at least one tool")
            self.session.selected = self.selected.copy()
            if self.later and not self.fast:
                self.exit(self.later(self.session))
                return
            staged_policy = (
                self.session.choice("staged-policy")
                if self.runner in self.selected
                else None
            )
            plan = self.session.preview(staged_policy=staged_policy)
            self.staged = (
                self.session.choice("staged-skills") if self.runner in plan else ()
            )
            self.skill_inputs = self.skill_snapshot()
            lines = [f"Deferred {tool}" for tool in self.items if tool not in plan]
            if self.staged:
                from scout_runner.project_skills import project_skills

                self.bundle = project_skills(self.root)
                for target, digest in self.skill_inputs.items():
                    action = "Preserve" if digest is not None else "Install"
                    lines.append(f"{action} {target}")
            for tool, item in plan.items():
                folder = item["path"]
                lines.append(f"{tool} {folder}")
                if "create-directory" in item["actions"]:
                    lines.append(f"Create directory {folder}")
                content = item.get("content", {})
                if content and tool == "code-scout":
                    lines.append(f"Create {item['config']}")
                else:
                    lines.extend(f"Create {folder / name}" for name in content)
                for name in item.get("preserve", []):
                    lines.append(f"Preserve {folder / name}")
                if item.get("digest") is not None:
                    lines.append(f"Preserve {item['config']}")
                for note in item["diagnostics"]:
                    if note.startswith("Install project skills in "):
                        if not self.staged:
                            lines.append(f"Deferred {note}")
                    else:
                        lines.append(f"Conflict {note}")
                for missing in item.get("missing", []):
                    if missing != "skills" or not self.staged:
                        lines.append(f"Deferred {missing}")
                lines.extend(f"Deferred {cmd}" for cmd in item.get("reviewed_steps", []))
            options = [Choice("Edit"), Choice("Cancel")]
            if not self.dry_run:
                options.append(Choice("Apply"))
            self.push(
                Step("Review", Text("\n".join(lines)), "Save setup?", tuple(options))
            )
        except (ValueError, RuntimeError, OSError) as error:
            self.hints(f"{error} · ")

    def skill_snapshot(self):
        from ai_factory.setup_all import _digest

        if self.runner not in self.session.plan:
            return {}
        paths = {}
        for name in self.session.choice("skills") or ():
            target = self.root / ".agents/skills" / name / "SKILL.md"
            if target.resolve() != target:
                raise ValueError(f"Unsafe skill path {target}")
            paths[target] = _digest(target)
        return paths

    def save(self):
        import shlex

        from ai_factory.setup_all import apply_setup
        from scout_runner.project_skills import project_skills
        from scout_runner.setup import validate_skills

        plan = self.session.plan
        apply_setup(self.root, plan, plan, dry_run=True)
        if self.skill_snapshot() != self.skill_inputs:
            raise ValueError("Project skills changed. Edit and review again.")
        if self.staged and (
            project_skills(self.root) != self.bundle or self.bundle[0] != self.staged
        ):
            raise ValueError("Skills changed")
        installed = []
        try:
            if self.staged:
                project_skills(self.root, install=True)
                validate_skills(self.root, self.staged)
                installed = [
                    path.parent.name for path, digest in self.skill_inputs.items()
                    if digest is None
                ]
            # Render against real workspace inputs, keeping the reviewed digests.
            try:
                fresh = self.session.preview()
            finally:
                self.session.plan = plan
            for tool, item in plan.items():
                current = fresh[tool]
                if any(current.get(key) != item.get(key) for key in (
                    "content", "inputs", "actions", "preserve", "digest", "path"
                )):
                    raise ValueError(f"{tool} inputs changed")
            apply_setup(self.root, fresh, fresh, dry_run=True)
            self.session.confirm()
        except Exception as error:
            installed = [
                path.parent.name for path, digest in self.skill_inputs.items()
                if digest is None and path.is_file()
            ]
            if installed:
                raise ValueError(f"{error} Installed skills {installed}") from error
            raise
        summary = [
            f"{tool} {item['path']} {item['actions']}" for tool, item in plan.items()
        ]
        if installed:
            summary.append("Installed skills " + ", ".join(installed))
        summary.extend(f"Deferred {tool}" for tool in self.items if tool not in plan)
        summary.extend(
            item["next_command"] for item in fresh.values() if item.get("missing")
        )
        summary.extend(
            step for item in plan.values() for step in item.get("reviewed_steps", [])
        )
        summary.append(f"factory setup --all --dry-run --workspace {shlex.quote(str(self.root))}")
        self.exit("\n".join(summary))

    def next_scope(self):
        for key in self.pending:
            if key not in self.editable:
                self.push(
                    Step("Editable paths", key, "Space-separated paths, quote spaces")
                )
                return True
        self.session.edit("editable", self.editable.copy())
        self.questions = [
            (story.id, criterion)
            for story in self.plan.stories
            if not story.inherited
            for criterion in story.acceptance_criteria
        ]
        self.rows = []
        self.checks = {}
        if self.questions:
            self.mapping_step()
        return bool(self.questions)

    def mapping_step(self):
        key, criterion = self.questions[len(self.rows)]
        self.push(
            Step(
                "Verification",
                f"{key} · {criterion}",
                f"+ ID command [args], existing IDs ({' '.join(self.checks)}) or defer",
            )
        )

    def validate_mapping(self, checks, rows):
        from dataclasses import replace
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from scout_runner.coverage import bind_coverage, selected_profile
        from scout_runner.policy import read_policy
        from scout_runner.setup import SetupDraft, render_policy, render_verification

        choice = self.session.choice
        criteria = {key: [] for key in self.pending}
        for (key, _), row in zip(self.questions, rows, strict=True):
            criteria[key].append(row)
        draft = SetupDraft(
            self.root,
            choice("provider"),
            choice("iterations"),
            choice("repository"),
            choice("skills"),
            self.editable.copy(),
            self.plan,
            checks,
            {k: tuple(v) for k, v in criteria.items()},
        )
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / draft.repository).mkdir(parents=True, exist_ok=True)
            for skill in draft.skills:
                file = root / ".agents/skills" / skill / "SKILL.md"
                file.parent.mkdir(parents=True)
                file.write_text(skill)
            target = root / ".evidence-scout/scout-runner"
            target.mkdir(parents=True, exist_ok=True)
            (target / "verification.toml").write_text(render_verification(draft))
            config = target / "runner.toml"
            config.write_text(render_policy(replace(draft, workspace=root)))
            preview_policy = config.read_text() if choice("staged-skills") else None
            policy = read_policy(root, config.relative_to(root))
            bind_coverage(self.plan, policy, selected_profile(policy))
        self.session.edit("verification", draft)
        self.session.edit("staged-policy", preview_policy)

    def action_back(self):
        if self.steps[self.index].heading == "Verification" and self.rows:
            self.rows.pop()
            self.checks = {name: self.checks[name] for row in self.rows for name in row}
        if self.steps[self.index].heading == "Reuse paths":
            self.editable.pop(self.steps[self.index - 1].guidance, None)
        elif (
            self.steps[self.index].heading == "Editable paths"
            and self.steps[self.index - 1].heading == "Reuse paths"
        ):
            for key in self.steps[self.index - 1].guidance.split():
                self.editable.pop(key, None)
        super().action_back()

    def skill_step(self):
        from pathlib import Path

        from scout_runner.wizard import installed_skills

        notes = []
        local = installed_skills(
            self.root, lambda *args: notes.append(" ".join(map(str, args)))
        )
        if next((Path.home() / ".agents/skills").glob("*/SKILL.md"), None):
            notes.insert(0, "Global-only skills cannot be used as project inputs.")
        if not local:
            notes.insert(0, "No usable project skills.")
        options = [
            "Stage engineering pack",
            "Refresh",
            "Defer skills",
            "Back",
            "Cancel",
        ]
        options.extend(f"Use local {name}" for name in local)
        return Step(
            "Project skills",
            "\n".join(notes),
            "Choose project skills",
            tuple(Choice(label) for label in options),
        )

    def counts(self, value):
        from scout_runner.setup import scoped_path
        from scout_runner.stories import read_plan

        stories = read_plan(scoped_path(self.root, str(value))).stories
        return (
            f"{len(stories)} stories, {sum(not s.inherited for s in stories)} pending"
        )

    def check(self, value):
        counts = self.counts(value)
        self.session.edit("prd", value)
        self.push(
            Step(
                "Confirm PRD",
                f"{value} · {counts}",
                "Use this file?",
                (Choice("Accept"),),
            )
        )

    def agent_settings(self):
        import tomllib

        from scout_runner.policy import resolve
        from scout_runner.setup import validate_provider
        from scout_runner.wizard import provider_defaults

        self.native = self.provider, self.limit = provider_defaults()
        try:
            path = resolve(self.root, ".ralph-tui/config.toml", "config")
            if path.is_file():
                data = tomllib.loads(path.read_text(encoding="utf8"))
                agent = data.get("agent", self.provider)
                count = data.get("maxIterations", self.limit)
                validate_provider(agent)
                if type(count) is not int or count < 0:
                    raise ValueError("Invalid maxIterations")
                self.imported = agent, count
                self.push(
                    Step(
                        "Ralph",
                        f"agent={agent}, maxIterations={count}"
                        + (" (unlimited)" if not count else ""),
                        "Import Ralph settings?",
                        (Choice("Keep CLI defaults"), Choice("Import")),
                    )
                )
                return
        except (OSError, ValueError) as error:
            self.agents(f"Skipping Ralph import: {error}")
            return
        self.agents()

    def agents(self, guidance=""):
        import shutil

        choices = []
        for name, title in (
            ("codex", "Codex"),
            ("claude", "Claude Code"),
            ("dsh", "DeepSeek Harness"),
        ):
            path = shutil.which(name)
            choices.append(
                Choice(
                    name,
                    f"{title} {path or ''}",
                    bool(path),
                    "" if path else "missing from PATH",
                )
            )
        if not self.session.runner_only:
            choices.append(Choice(self.defer))
        default = self.provider
        if not any(c.detected for c in choices):
            guidance += " No agent installed."
            default = self.defer
        self.push(Step("Agent", guidance, "Coding agent", tuple(choices), default))
