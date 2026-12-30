import shlex
import sys
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

from scout_core.storage import initialize_workspace_directory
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
    if not navigate and step == 1 and label == "PRD path":
        print("Enter accepts the default. Type back or cancel to exit.")
    while True:
        try:
            answer = input(f"{step}. {label} [{default or 'required'}] ").strip()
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


def installed_skills(root, report):
    from scout_runner.setup import validate_skills

    directory = root / ".agents/skills"
    installed = []
    try:
        for path in sorted(directory.glob("*/SKILL.md")):
            name = path.parent.name
            try:
                validate_skills(root, (name,))
                path.read_bytes()
                installed.append(name)
            except (ValueError, OSError, RuntimeError) as error:
                report(path, error)
    except OSError as error:
        report(error)
    return installed


def provider_defaults():
    import shutil

    names = ("codex", "claude", "dsh")
    return next((name for name in names if shutil.which(name)), "codex"), 4


def select_defaults(workspace: Path) -> tuple[str, int, tuple[str, ...]] | None:
    import shutil
    import tomllib

    from scout_runner.setup import validate_provider, validate_skills

    root = workspace.resolve()
    provider, limit = provider_defaults()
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

    for name in ("codex", "claude", "dsh"):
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

    def skills(value: str) -> tuple[str, ...]:
        result = tuple(item.strip() for item in value.split(","))
        validate_skills(root, result)
        return result

    from scout_runner.project_skills import project_skills

    directory = root / ".agents/skills"
    while True:
        budget = prompt(4, "Maximum iterations (0 unlimited)", str(limit), iterations)
        if budget is None:
            return None
        try:
            while True:
                installed = installed_skills(root, print)
                if installed:
                    chosen = prompt(
                        5,
                        "Project skills (comma separated)",
                        ", ".join(installed),
                        skills,
                        navigate=True,
                    )
                    return (selected, budget, chosen) if chosen else None

                print(
                    f"No usable project skills in {directory}. Check SKILL.md."
                )
                global_dir = Path.home() / ".agents/skills"
                if next(global_dir.glob("*/SKILL.md"), None):
                    print(f"Global skills in {global_dir} are ineligible for Runner.")
                while True:
                    action = prompt(
                        5,
                        "Install / Rescan / Back / Cancel",
                        "install",
                        str.lower,
                        navigate=True,
                    )
                    if action is None:
                        return None
                    if action == "rescan":
                        break
                    if action != "install":
                        print("Invalid choice.")
                        continue
                    try:
                        bundles, destination = project_skills(root)
                        print(
                            "Engineering skills:", ", ".join(bundles), "in", destination
                        )
                        answer = prompt(
                            5,
                            "Install project skills? yes/no",
                            "no",
                            str.lower,
                            navigate=True,
                        )
                        if answer is None:
                            return None
                        if answer == "yes":
                            project_skills(root, install=True)
                            break
                        if answer == "no":
                            print("Installation skipped. Setup cancelled.")
                            return None
                        print("Installation skipped. Only yes confirms.")
                    except (ValueError, OSError, RuntimeError) as error:
                        print(
                            f"Install failed: {error}. Check conflicts in {directory}."
                        )
        except Back:
            limit = budget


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

    def command(value):
        argv = tuple(shlex.split(value))
        if not argv or not argv[0]:
            raise ValueError("Enter a command")
        print(f"argv: {list(argv)!r}")
        return argv

    index = 0
    while stories:
        try:
            if index == 0:
                story = stories[0]
                key = story.id
                default = editable.get(key, ())
                _, marker, directory = story.description.rpartition("Work in ")
                if (
                    not default
                    and marker
                    and directory.endswith(".")
                    and all(s.description.endswith(marker + directory) for s in stories)
                ):
                    candidate = directory[:-1]
                    try:
                        if paths(candidate) == (candidate,) and (root / candidate).is_dir():
                            default = (candidate,)
                    except (ValueError, OSError, RuntimeError):
                        pass
                if not default:
                    print("Required. Enter a relative path such as src or type cancel to exit.")
                items = prompt(
                    6,
                    "All open stories: editable paths (space separated, quote spaces)",
                    shlex.join(default),
                    paths,
                    navigate=True,
                )
                if items is None:
                    return None
                editable = {s.id: items for s in stories}
                index = 1
                continue

            def choose(value):
                if value == "+":
                    return ()
                if not value:
                    raise ValueError("Choose at least one check")
                return selection(value, checks)

            group = prompt(
                7,
                f"Checks for every criterion across all open stories {list(checks)} (space separated), + to add",
                " ".join(checks),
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
            for row in criteria.values():
                row[:] = [group] * len(row)
            break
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


def quick_draft(root, prd):
    """Recognize explicit project-local pytest instructions in Ralph stories."""
    import re
    import shutil

    plan = read_plan(root / prd)
    stories = [story for story in plan.stories if not story.inherited]
    skills = tuple(installed_skills(root, print))
    provider, limit = provider_defaults()
    if not stories or not skills or not shutil.which(provider):
        return None
    tests = []
    directories = set()
    for story in stories:
        match = re.fullmatch(
            r"From ([\w/-]+) run \.venv/bin/python -m pytest -q "
            r"(tests/[\w/.-]+\.py(?: tests/[\w/.-]+\.py)*) and require exit 0\.",
            story.acceptance_criteria[-1],
        )
        if not match or not story.description.endswith(f"Work in {match[1]}."):
            return None
        directories.add(match[1])
        tests.extend(match[2].split())
    if len(directories) != 1:
        return None
    directory = directories.pop()
    try:
        repo = scoped_path(root, directory)
        if repo == root or not (repo / ".venv/bin/python").is_file():
            return None
        for test in tests:
            if not scoped_path(repo, test).is_file():
                return None
    except (ValueError, OSError, RuntimeError):
        return None
    argv = (
        f"{directory}/.venv/bin/python", "-m", "pytest", "-q",
        *(f"{directory}/{test}" for test in dict.fromkeys(tests)),
    )
    return SetupDraft(
        root, provider, limit, ".", skills,
        {story.id: (directory,) for story in stories}, plan, {"pytest": argv},
        {story.id: (("pytest",),) * len(story.acceptance_criteria) for story in stories},
    )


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
        draft = defaults if isinstance(defaults, SetupDraft) else collect_draft(root, prd, defaults)
        if not draft:
            return False
        contents = [render_policy(draft), render_verification(draft)]
        if isinstance(defaults, SetupDraft):
            print(f"{prd} · {len(draft.editable)} open · {draft.provider} · {draft.iterations} iterations")
            print("Editable:", *next(iter(draft.editable.values())))
            print("Skills:", len(draft.skills), "project skills")
            print("Shared check:", shlex.join(draft.checks["pytest"]))
            action = prompt(
                1, "Start / edit / cancel", "start", str.lower
            )
            if action == "start":
                action = "confirm"
        else:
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
        if initialize_workspace_directory("scout-runner", root) != folder:
            raise ValueError("Migrate legacy runner storage before setup")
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
