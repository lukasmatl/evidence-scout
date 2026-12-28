import shlex
import sys
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

from scout_runner.policy import disjoint
from scout_runner.setup import SetupDraft, scoped_path
from scout_runner.stories import read_plan, summarize_prd

T = TypeVar("T")


def prompt(
    step: int,
    label: str,
    default: str,
    validate: Callable[[str], T],
    *,
    navigate: bool = False,
) -> T | None:
    if not sys.stdin.isatty():
        print("Run scout-runner setup in an interactive terminal.", file=sys.stderr)
        return None
    if not navigate:
        print("Enter accepts the default. Type back or cancel to exit.")
    while True:
        try:
            answer = input(f"{step}. {label} [{default}] ").strip()
            if navigate and answer.lower() == "back":
                raise Back
            if answer.lower() in {"back", "cancel"}:
                return None
            return validate(answer or default)
        except (EOFError, KeyboardInterrupt):
            print("Setup cancelled.")
            return None
        except (ValueError, OSError, RuntimeError) as error:
            print(f"{error}. Try again.")


def select_prd(workspace: Path, default: str = "tasks/prd.json") -> Path | None:
    root = workspace.resolve()
    if not root.is_dir():
        print(f"Choose an existing workspace with --cwd: {root}", file=sys.stderr)
        return None

    def validate(value: str) -> Path:
        path = (root / value).resolve()
        relative = path.relative_to(root)
        counts = summarize_prd(path)
        print(
            f"{relative}: {counts['total']} total, {counts['passed']} passed, "
            f"{counts['open']} open"
        )
        return relative

    return prompt(1, "PRD path", default, validate)


def select_defaults(workspace: Path) -> tuple[str, int, tuple[str, ...]] | None:
    import shutil
    import tomllib

    from scout_runner.setup import validate_provider, validate_skills

    root = workspace.resolve()
    names = ("codex", "claude", "dsh")
    provider = next((name for name in names if shutil.which(name)), "codex")
    limit = 4
    config = root / ".ralph-tui/config.toml"
    if config.is_file():
        try:
            data = tomllib.loads(config.read_text(encoding="utf8"))
            agent = data.get("agent", provider)
            count = data.get("maxIterations", limit)
            print(f"Ralph preview: agent={agent!r}, maxIterations={count!r}")
            validate_provider(agent)
            if type(count) is not int or count < 0:
                raise ValueError("Invalid maxIterations")

            def decision(value: str) -> str:
                if value not in ("yes", "no"):
                    raise ValueError("Choose yes or no")
                return value

            choice = prompt(2, "Import Ralph defaults? yes/no", "no", decision)
            if choice is None:
                return None
            if choice == "yes":
                provider, limit = agent, count
        except (OSError, ValueError) as error:
            print(f"Skipping Ralph import: {error}")

    def available(value: str) -> str:
        validate_provider(value)
        if not shutil.which(value):
            raise ValueError(f"{value} unavailable")
        return value

    for name in names:
        print(f"{name}: {shutil.which(name) or 'unavailable'}")
    selected = prompt(3, "Project provider", provider, available)
    if selected is None:
        return None
    print(
        "One worker. Repository app at workspace root. Explicit editable scopes follow."
    )
    print("Agents must leave edits unstaged and uncommitted for review.")

    def iterations(value: str) -> int:
        if not value.isdecimal():
            raise ValueError("Enter a nonnegative integer")
        return int(value)

    budget = prompt(4, "Maximum iterations (0 unlimited)", str(limit), iterations)
    if budget is None:
        return None
    while True:
        installed = sorted(
            path.parent.name
            for path in (root / ".agents/skills").glob("*/SKILL.md")
            if path.is_file()
        )
        if installed:
            break
        print("factory equip install --pack engineering --scope project")
        if prompt(5, "Rescan project skills or cancel", "rescan", str) is None:
            return None

    def skills(value: str) -> tuple[str, ...]:
        result = tuple(item.strip() for item in value.split(","))
        validate_skills(root, result)
        return result

    chosen = prompt(5, "Project skills (comma separated)", ", ".join(installed), skills)
    return (selected, budget, chosen) if chosen else None


class Back(Exception):
    pass


def collect_draft(
    workspace: Path, prd: Path, defaults: tuple[str, int, tuple[str, ...]]
) -> SetupDraft | None:
    root = workspace.resolve()
    plan = read_plan(root / prd)
    provider, budget, skills = defaults
    stories = [s for s in plan.stories if not s.inherited]
    print(f"Only allowed provider: {provider}. Type back to revise or cancel to exit.")
    editable = {}
    checks = {}
    criteria = {s.id: [() for _ in s.acceptance_criteria] for s in stories}
    questions = [
        (s.id, i, c) for s in stories for i, c in enumerate(s.acceptance_criteria, 1)
    ]

    def paths(value):
        items = tuple(shlex.split(value))
        resolved = [scoped_path(root, item) for item in items]
        if not items or root in resolved:
            raise ValueError("Choose paths below the workspace")
        disjoint(tuple(resolved), "editable")
        return items

    def selection(value, options):
        items = tuple(value.split())
        if not items or not set(items) <= set(options):
            raise ValueError("Choose listed names")
        return items

    def confirm(value):
        if value not in ("yes", "no"):
            raise ValueError("Choose yes or no")
        return value == "yes"

    def command(value):
        argv = tuple(shlex.split(value))
        if not argv or not argv[0]:
            raise ValueError("Enter a command")
        print(f"argv: {list(argv)!r}")
        return argv

    index = 0
    while index < len(stories) + len(questions):
        try:
            if index < len(stories):
                key = stories[index].id
                items = prompt(
                    6,
                    f"{key} editable paths (space separated, quote spaces)",
                    shlex.join(editable.get(key, ())),
                    paths,
                    navigate=True,
                )
                if items is None:
                    return None
                editable[key] = items
                remaining = [s.id for s in stories[index + 1 :]]
                if remaining:
                    targets = prompt(
                        6,
                        f"Reuse {items} for IDs from {remaining} (space separated)",
                        "none",
                        lambda v, remaining=remaining: (
                            () if v == "none" else selection(v, remaining)
                        ),
                        navigate=True,
                    )
                    if targets is None:
                        return None
                    if targets:
                        approved = prompt(
                            6,
                            f"Apply {items} to {targets}? yes/no",
                            "no",
                            confirm,
                            navigate=True,
                        )
                        if approved is None:
                            return None
                        if approved:
                            editable.update(dict.fromkeys(targets, items))
                index += 1
                continue

            key, number, criterion = questions[index - len(stories)]
            label = f"{key} criterion {number}: {criterion}"

            def choose(value, label=label):
                if value == "+":
                    return ()
                if not value:
                    raise ValueError(f"{label} needs a check")
                return selection(value, checks)

            group = prompt(
                7,
                f"{label}. Checks {list(checks)} (space separated), + to add",
                " ".join(criteria[key][number - 1]),
                choose,
                navigate=True,
            )
            if group is None:
                return None
            if not group:

                def unique(name):
                    if (
                        not name
                        or name.split() != [name]
                        or name in checks
                        or name in {"+", "back", "cancel"}
                    ):
                        raise ValueError("Enter a distinct check name")
                    return name

                name = prompt(7, "Check name", "", unique, navigate=True)
                if name is None:
                    return None
                argv = prompt(
                    7,
                    "Command (quote arguments containing spaces)",
                    "",
                    command,
                    navigate=True,
                )
                if argv is None:
                    return None
                checks[name] = argv
                continue
            if index == len(stories) and len(questions) > 1:
                approved = prompt(
                    7,
                    f"Apply {group} to every criterion across all open stories? yes/no",
                    "no",
                    confirm,
                    navigate=True,
                )
                if approved is None:
                    return None
                if approved:
                    for row in criteria.values():
                        row[:] = [group] * len(row)
                    break
            criteria[key][number - 1] = group
            index += 1
        except Back:
            index = max(0, index - 1)
    return SetupDraft(
        root,
        provider,
        budget,
        ".",
        skills,
        editable,
        plan,
        checks,
        {key: tuple(row) for key, row in criteria.items()},
    )


def publish(targets, contents):
    from tempfile import TemporaryDirectory

    folder = targets[0].parent
    created = []
    try:
        for directory in (folder.parent, folder):
            if not directory.exists():
                directory.mkdir()
                created.append(directory)
        with TemporaryDirectory(dir=folder) as tmp:
            replacements = []
            for target, content in zip(targets, contents, strict=True):
                staged = Path(tmp) / target.name
                staged.write_text(content)
                backup = staged.with_suffix(".old")
                if target.exists():
                    backup.hardlink_to(target)
                replacements.append((staged, target, backup))
            written = []
            try:
                for staged, target, backup in replacements:
                    staged.replace(target)
                    written.append((target, backup))
            except OSError:
                for target, backup in reversed(written):
                    if backup.exists():
                        backup.replace(target)
                    else:
                        target.unlink()
                raise
    except OSError:
        for directory in reversed(created):
            if not any(directory.iterdir()):
                directory.rmdir()
        raise


def review(root, prd, defaults, force):
    from tempfile import TemporaryDirectory

    from scout_runner.coverage import bind_coverage, selected_profile
    from scout_runner.policy import read_policy
    from scout_runner.setup import render_policy, render_verification

    folder = root / ".evidence-scout/scout-runner"
    targets = [folder / name for name in ("runner.toml", "verification.toml")]
    if any(path.is_symlink() for path in [folder.parent, folder, *targets]):
        raise ValueError("Refusing symlink")
    existing = any(path.exists() for path in targets)
    if existing and not force:
        raise ValueError("Existing configuration requires --force")
    while True:
        draft = collect_draft(root, prd, defaults)
        if not draft:
            return False
        contents = [render_policy(draft), render_verification(draft)]
        print("Workspace", root, "PRD", prd)
        for path, content in zip(targets, contents, strict=True):
            print(path, content, sep="\n")
        action = prompt(
            8,
            "confirm replacement / edit / cancel"
            if existing
            else "confirm / edit / cancel",
            "cancel",
            str.lower,
        )
        if action == "edit":
            defaults = select_defaults(root)
            if not defaults:
                return False
            continue
        if action != "confirm":
            return False
        with TemporaryDirectory(dir=root) as tmp:
            config = Path(tmp) / "runner.toml"
            verification = config.with_name("verification.toml")
            verification.write_text(contents[1])
            config.write_text(
                contents[0].replace(
                    'policy = ".evidence-scout/scout-runner/verification.toml"',
                    f'policy = "{verification.relative_to(root)}"',
                )
            )
            policy = read_policy(root, config.relative_to(root))
            bind_coverage(draft.plan, policy, selected_profile(policy))
        publish(targets, contents)
        for command in ("plan", "run"):
            print(
                shlex.join(
                    [
                        "scout-runner",
                        command,
                        str(prd),
                        "--config",
                        str(targets[0].relative_to(root)),
                    ]
                )
            )
        return prd, targets[0].relative_to(root)
