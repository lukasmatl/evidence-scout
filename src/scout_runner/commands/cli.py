"""Command-line entry point for Scout Runner."""

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path

from scout_core.storage import initialize_workspace_directory
from scout_core.storage_help import STORAGE_HELP
from scout_runner.policy import launch_command, resolve_job
from scout_runner.providers import claude, codex, dsh
from scout_runner.stories import Plan, read_plan

PROVIDERS = {"claude": claude, "codex": codex, "dsh": dsh}


def local_output(*argv: str) -> str:
    result = subprocess.run(
        argv, stdin=subprocess.DEVNULL, capture_output=True, timeout=5, check=True
    )
    return result.stdout.decode(errors="replace").strip()


def probe(name: str, executable: str) -> dict:
    adapter = PROVIDERS[name]
    report = dict(
        provider=name,
        available=False,
        authentication="unknown",
        enforced={},
        estimates={},
    )
    try:
        version = local_output(executable, "--version")
        if not version:
            return dict(report, error="empty version")
        report["version"] = version
        args = ("exec",) if adapter is codex else ()
        help_text = local_output(executable, *args, "--help")
    except (OSError, subprocess.SubprocessError) as exc:
        return dict(report, error=str(exc))
    flags = set(re.findall(r"(?<!\S)-[a-zA-Z-]+(?=[,=\s]|$)", help_text))
    missing = sorted(set(adapter.FLAGS) - flags)
    if missing:
        return dict(report, error="missing flags " + ", ".join(missing))
    return dict(
        report,
        available=True,
        flags=adapter.FLAGS,
        input=adapter.INPUT,
        resume=adapter.RESUME,
        permissions=codex.SANDBOX if adapter is codex else adapter.PERMISSIONS,
        enforced={"sandbox": codex.SANDBOX} if adapter is codex else {},
        estimates={"cost_usd": "unknown", "tokens": "unknown"},
        metering="reported cost" if adapter is claude else "reported tokens",
    )


def schedule(plan: Plan) -> dict:
    inherited = [s.id for s in plan.stories if s.inherited]
    complete = frozenset(inherited)
    blockers = {
        s.id: [parent for parent in s.depends_on if parent not in complete]
        for s in plan.stories
        if not s.inherited and not complete.issuperset(s.depends_on)
    }
    waves = []
    while ready := plan.ready(complete, frozenset()):
        wave = [story.id for story in ready]
        waves.append(wave)
        complete = complete.union(wave)
    return dict(
        inherited=inherited,
        verified=0,
        waves=waves,
        blockers=blockers,
        exclusions=inherited,
        no_op=not waves,
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=STORAGE_HELP,
        prog="scout-runner",
        description="Schedule and supervise Scout stories in a local workspace.",
    )
    commands = parser.add_subparsers(dest="command")
    for name in ("validate", "plan", "run"):
        command = commands.add_parser(name)
        source = command.add_mutually_exclusive_group(required=True)
        source.add_argument("plan", nargs="?", type=Path)
        source.add_argument("--prd", dest="prd", type=Path)
        for option in ("--agent", "--model", "--variant"):
            command.add_argument(
                option, help="Pinned at launch. Changes require a new run."
            )
        command.add_argument("--task-range")
        command.add_argument("--config", type=Path)
        command.add_argument("--json", action="store_true")
        if name != "validate":
            command.add_argument("--iterations", type=int)
    command.add_argument("--managed-worktree", "--worktree", action="store_true")
    command.add_argument("--no-setup", action="store_true")
    command.add_argument("--controller", action="store_true", help=argparse.SUPPRESS)
    command.description = (
        "Interactive terminals with Textual wait for s to start or q to quit. "
        "Use --prd, --task-range, --agent, --model, --variant "
        "and --iterations before launch. q detaches with a reattach command. "
        "JSON, noninteractive and core-only runs are headless."
    )
    command.add_argument(
        "--headless",
        "--no-tui",
        action="store_true",
        help="run without the live queue",
    )
    batch = commands.add_parser("batch")
    batch.add_argument("manifest", type=Path)
    batch.add_argument("--workers", type=int, default=1)
    batch.add_argument("--continue-on-failure", action="store_true")
    batch.add_argument("--resume", action="store_true")
    doctor = commands.add_parser("doctor")
    doctor.add_argument("--provider", choices=PROVIDERS, required=True)
    doctor.add_argument("--json", action="store_true")
    doctor.add_argument("--config", type=Path)
    import sqlite3
    from uuid import UUID

    from scout_runner.storage.journal import query, request_cancel, request_pause

    target = commands.add_parser("tui").add_mutually_exclusive_group(required=True)
    target.add_argument("run_id", type=UUID, nargs="?")
    target.add_argument("--batch", type=Path)
    budget = commands.add_parser("budget")
    budget.add_argument("run_id", type=UUID)
    budget.add_argument("delta", type=int, choices=(-10, 10))
    budget.add_argument("--delivery", required=True, type=UUID)
    for name in ("report", "status", "inspect", "pause", "cancel", "resume", "export"):
        command = commands.add_parser(name)
        command.add_argument("run_id", type=UUID)
        if name == "resume":
            command.add_argument("--preview", action="store_true")
        if name == "export":
            command.add_argument("--out", type=Path)
        if name == "report":
            mode = command.add_mutually_exclusive_group()
            mode.add_argument("--save", action="store_true")
            mode.add_argument("--read", action="store_true")
        if name in ("inspect", "status"):
            command.add_argument("--after", type=int, default=0)
        if name == "inspect":
            command.add_argument("story")
        command.add_argument("--json", action="store_true")
    setup = commands.add_parser("setup", aliases=["init"])
    setup.add_argument("--tui", action="store_true", help="Open Runner setup wizard")
    setup.add_argument("--force", action="store_true")
    setup.add_argument("--cwd", type=Path, default=Path.cwd())
    setup.add_argument("--prd")
    migrate = commands.add_parser(
        "migrate-run",
        description="Stop old controllers before upgrading. Defaults to dry run.",
    )
    migrate.add_argument("run_id", type=UUID)
    migrate.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "migrate-run":
        from scout_runner.storage.journal import migrate_run

        print("Stop old controllers before switching versions.")
        try:
            print(migrate_run(Path.cwd(), args.run_id, apply=args.apply))
            return 0
        except (OSError, ValueError, sqlite3.Error) as exc:
            print(exc)
            return 1
    if args.command in ("setup", "init"):
        if args.tui:
            from ai_factory.setup_all import launch_wizard

            return launch_wizard(args.cwd, args.prd, runner_only=True)
        from scout_runner.wizard import review, select_defaults, select_prd

        prd = select_prd(
            args.cwd, args.prd if args.prd is not None else "tasks/prd.json"
        )
        if prd is None:
            return 1
        defaults = select_defaults(args.cwd)
        try:
            saved = defaults and review(args.cwd.resolve(), prd, defaults, args.force)
            return 0 if saved else 1
        except (ValueError, OSError) as exc:
            print(exc)
            return 1
    if args.command == "tui":
        try:
            from scout_runner.tui.app import QueueApp
        except ModuleNotFoundError as exc:
            if exc.name != "textual":
                raise
            parser.error("install code-scout[tui] to use the terminal queue")
        try:
            if args.batch:
                from scout_runner.tui.app import BatchApp

                BatchApp(args.batch).run()
            else:
                initialize_workspace_directory("scout-runner", Path.cwd())
                QueueApp(Path.cwd(), args.run_id).run()
        except (ValueError, OSError, sqlite3.Error) as exc:
            parser.error(str(exc))
        return 0
    if args.command == "export":
        from scout_runner.execution.reconcile import export_plan

        try:
            initialize_workspace_directory("scout-runner", Path.cwd())
            export_plan(Path.cwd(), args.run_id, args.out)
        except Exception as exc:
            print(f"Export blocked: {exc}", file=sys.stderr)
            return 3
        return 0
    if args.command == "budget":
        from scout_runner.storage.journal import adjust

        ack = adjust(Path.cwd(), args.run_id, args.delta, args.delivery)
        print(json.dumps(ack or {"duplicate": True}))
        if ack and ack.get("continue"):
            try:
                from scout_runner.execution.reconcile import resume

                return resume(Path.cwd(), args.run_id)
            except BlockingIOError:
                return 0
            except Exception as exc:
                print(f"Resume blocked: {exc}", file=sys.stderr)
                return 3
        return 0
    if args.command == "resume":
        from scout_runner.execution.reconcile import resume

        try:
            return resume(Path.cwd(), args.run_id, preview=args.preview)
        except Exception as exc:
            print(f"Resume blocked: {exc}", file=sys.stderr)
            return 3
    if args.command in ("report", "status", "inspect", "pause", "cancel"):
        try:
            initialize_workspace_directory("scout-runner", Path.cwd())
            if args.command == "pause":
                request_pause(Path.cwd(), args.run_id)
            if args.command == "cancel":
                request_cancel(Path.cwd(), args.run_id)
            result = query(
                Path.cwd(),
                args.run_id,
                getattr(args, "story", None),
                after=getattr(args, "after", 0),
            )
            if args.command == "report":
                from scout_runner.storage.report import local_report, summarize

                result = summarize(result)
                if args.save or args.read:
                    result = local_report(
                        args.run_id, result, save=args.save, workspace=Path.cwd()
                    )
        except (ValueError, OSError, sqlite3.Error) as exc:
            parser.error(str(exc))
        print(json.dumps(result, indent=None if args.json else 2))
        return 0
    if args.command == "doctor":
        executable = args.provider
        if args.config:
            from scout_runner.policy import read_policy

            try:
                policy = read_policy(Path.cwd(), args.config)
                executable = dict(policy.providers)[args.provider]
            except (KeyError, ValueError, OSError) as exc:
                parser.error(str(exc))
        result = probe(args.provider, executable)
        print(json.dumps(result, indent=None if args.json else 2))
        if not result["available"]:
            print(result["error"], file=sys.stderr)
            return 2
        return 0
    if args.command:
        try:
            if args.command == "batch":
                return run_batch(
                    args.manifest, args.workers, args.continue_on_failure, args.resume
                )
            if args.command == "run" and args.managed_worktree:
                from contextlib import chdir

                source = Path.cwd()
                with chdir(create_worktree(source)):
                    return execute_plan(args, parser)
            return execute_plan(args, parser)
        except (ValueError, OSError) as exc:
            parser.error(str(exc))
    return 0


def create_worktree(source):
    from uuid import uuid4

    def git(*options):
        result = subprocess.run(
            ["git", "-C", str(source), *options], capture_output=True, text=True
        )
        if result.returncode:
            raise ValueError(result.stderr)
        return result.stdout.rstrip("\n")

    if source.resolve() != source or git("rev-parse", "--show-toplevel") != str(source):
        raise ValueError("managed runs require a physical repository root")
    base = git("rev-parse", "--verify", "HEAD^{commit}")
    if git(
        "status", "--porcelain", "--untracked-files=all", "--ignore-submodules=none"
    ):
        raise ValueError("dirty source")
    target = source.with_name(f"{source.name}-runner-{uuid4()}")
    target.mkdir()
    git("worktree", "add", "--detach", str(target), base)
    print(json.dumps(dict(worktree=str(target), base=base)), file=sys.stderr)
    return target


def execute_plan(args, parser):
    try:
        from scout_runner.stories import select_range

        configured = False
        args.plan = args.prd or args.plan
        plan = select_range(read_plan(args.plan), args.task_range)
        if args.command in ("plan", "run") and not args.config:
            if any(not story.inherited for story in plan.stories):
                for candidate in (
                    Path(".evidence-scout/scout-runner/runner.toml"),
                    Path("runner.toml"),
                ):
                    if candidate.exists() or candidate.is_symlink():
                        args.config = candidate
                        break
                if (
                    args.command == "run"
                    and args.prd
                    and not (
                        args.config
                        or args.no_setup
                        or args.headless
                        or args.json
                        or args.controller
                    )
                    and sys.stdin.isatty()
                    and sys.stdout.isatty()
                ):
                    from scout_runner import wizard

                    root = Path.cwd()
                    prd = args.prd
                    defaults = wizard.quick_draft(root, prd)
                    if defaults is None:
                        prd = wizard.select_prd(root, str(args.prd))
                        defaults = prd and wizard.select_defaults(root)
                    saved = defaults and wizard.review(root, prd, defaults, False)
                    if not saved:
                        return 1
                    args.prd, args.config = saved
                    args.plan = args.prd
                    plan = select_range(read_plan(args.plan), args.task_range)
                    configured = True
        report = dict(name=plan.name, stories=len(plan.stories), mappings=[])
        if (
            any(x is not None for x in (args.agent, args.model, args.variant))
            and not args.config
        ):
            parser.error("Agent options require --config")
        if args.command == "plan" and args.config:
            initialize_workspace_directory("scout-runner", Path.cwd())
        if (args.prd and not args.config and args.command != "validate") or (
            args.command == "run"
            and not any(not story.inherited for story in plan.stories)
        ):
            import shlex

            passed = sum(story.inherited for story in plan.stories)
            remaining = len(plan.stories) - passed
            if remaining:
                parser.error(
                    f"Missing policy (--config). Run interactively: "
                    f"scout-runner run --prd {shlex.quote(str(args.prd))}"
                )
            report.update(passed=passed, open=remaining)
            message = f"{passed} passed, {remaining} open"
            print(json.dumps(report) if args.json else message)
            return 0
        if args.config:
            from scout_runner.coverage import bind_coverage, selected_profile
            from scout_runner.policy import read_policy

            policy = read_policy(
                Path.cwd(),
                args.config,
                agent=args.agent,
                model=args.model,
                variant=args.variant,
                iterations=getattr(args, "iterations", None),
            )
            profile = selected_profile(policy)
            args.base_policy = policy
            try:
                bindings = bind_coverage(plan, policy, profile)
            except ValueError as exc:
                if args.command == "validate":
                    raise
                import shlex

                parser.error(
                    f"{exc}. Run scout-runner setup --force --prd "
                    f"{shlex.quote(str(args.plan))}"
                )
            policy = resolve_job(Path.cwd(), plan, policy)
            report["sources"] = policy.sources
            report["provider"] = policy.provider
            report["choice"] = policy.choice
            report["iterations"] = policy.iterations
            if args.command == "run":
                if not args.controller:
                    outcome = handle_active_run(args)
                    if outcome is not None:
                        return outcome
                if (
                    not (args.headless or args.json)
                    and sys.stdin.isatty()
                    and sys.stdout.isatty()
                ):
                    try:
                        import textual  # noqa: F401

                        from scout_runner.tui.app import QueueApp  # noqa: F401
                    except ModuleNotFoundError as exc:
                        if exc.name != "textual":
                            raise
                    else:
                        return interactive(args, plan, policy)
                    if configured:
                        try:
                            answer = input("Start now? [y/N] ")
                        except (EOFError, KeyboardInterrupt):
                            return 1
                        if answer.strip().lower() not in ("y", "yes"):
                            return 0
                return dispatch(
                    [(Path.cwd(), plan, args.config, policy, args.plan)],
                    1,
                    announce=args.controller,
                )
            report["mappings"] = [asdict(binding) for binding in bindings]
            if args.command == "plan":
                report.update(schedule(plan))
                scopes = dict(policy.stories)
                report.update(
                    skills=policy.skills,
                    provider=policy.provider,
                    providers={
                        s.id: scopes[s.id].providers
                        for s in plan.stories
                        if not s.inherited
                    },
                    budgets=dict(
                        max_turns=policy.max_turns,
                        timeout_seconds=policy.timeout_seconds,
                        run_timeout_seconds=policy.run_timeout_seconds,
                    ),
                )
    except BlockingIOError:
        parser.error(
            "Workspace busy. Check for a Runner in this or a nested workspace."
        )
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    if args.json or args.command == "plan":
        print(json.dumps(report, indent=None if args.json else 2))
    else:
        print(f"{plan.name} ({len(plan.stories)} stories)")
    return 0


def handle_active_run(args):
    import time

    from scout_runner.storage.journal import active_run, query, request_cancel

    root = Path.cwd()
    run = active_run(root)
    if run is None:
        return None
    command = f"scout-runner tui {run}"
    if args.headless or args.json or not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise ValueError(f"Run {run} already active. Use {command}")
    owner = query(root, run, None)
    titles = dict(owner.get("queue", []))
    title = next(
        (
            titles.get(row["story_id"])
            for row in owner["stories"]
            if row["state"] == "active"
        ),
        None,
    )
    print(f"PRD {owner.get('prd_path') or 'unknown'} | Story {title or 'unknown'}")
    print(f"Active run {run} in {root}")
    try:
        action = (
            input("Open / stop / restart (stop and start fresh) / quit [open] ")
            .strip()
            .lower()
        )
    except (EOFError, KeyboardInterrupt):
        return 1
    if action in ("", "open"):
        try:
            from scout_runner.tui.app import QueueApp
        except ModuleNotFoundError:
            print(f"TUI unavailable. Use scout-runner status {run}")
            return 1
        QueueApp(root, run).run()
        return 0
    if action not in ("stop", "restart"):
        return 0
    if active_run(root) != run:
        raise ValueError("Active run changed. Retry to see the current run.")
    request_cancel(root, run)
    print(f"Cancellation requested for {run}. Waiting for shutdown.")
    deadline = time.monotonic() + 30
    while active_run(root) == run:
        if time.monotonic() >= deadline:
            raise ValueError(f"Still stopping. Check scout-runner status {run}")
        time.sleep(0.25)
    if active_run(root) is not None:
        raise ValueError("Another run started during shutdown.")
    return None if action == "restart" else 0


def interactive(args, plan, policy):
    import shlex
    from uuid import UUID

    from scout_runner.tui.app import Preview, QueueApp

    screen = Preview(plan, policy)
    screen.base_policy = getattr(args, "base_policy", policy)
    if getattr(policy, "sources", None):
        screen.origin = str(policy.sources)
    screen.path = args.plan
    if screen.span:
        from scout_runner.stories import read_plan

        screen.full = read_plan(args.plan)
    if not screen.run():
        return 0
    command = [
        sys.executable,
        "-m",
        "scout_runner.commands.cli",
        "run",
        str(screen.path),
        "--config",
        str(args.config),
        "--headless",
        "--controller",
    ]
    for key, value in (screen.policy.choice or {}).items():
        if value:
            command.extend(["--" + key, value])
    if screen.span:
        command.append(f"--task-range={screen.span}")
    command.extend(["--iterations", str(screen.policy.iterations)])
    child = subprocess.Popen(
        command,
        start_new_session=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    from select import select

    if not select([child.stdout], [], [], 10)[0]:
        child.stdout.close()
        raise ValueError("Controller did not report a run ID within 10 seconds")
    line = child.stdout.readline().strip()
    if not line.startswith("Scout run "):
        with child:
            raise ValueError(line + child.stdout.read())
    run_id = UUID(line.removeprefix("Scout run "))
    child.stdout.close()
    QueueApp(Path.cwd(), run_id).run()
    print(
        f"Run {run_id}\ncd {shlex.quote(str(Path.cwd()))} && scout-runner tui {run_id}"
    )

    return 0


def run_batch(manifest: Path, workers: int, keep=False, restart=False) -> int:
    import tomllib

    from scout_runner.coverage import bind_coverage, selected_profile
    from scout_runner.policy import read_policy, string, table

    manifest = manifest.resolve(strict=True)
    base = manifest.parent
    raw = manifest.read_bytes()
    data = table(tomllib.loads(raw.decode()), "batch", "jobs turn_budget")
    jobs = data.get("jobs")
    if not isinstance(jobs, list) or not jobs or workers < 1:
        raise ValueError("expected jobs and a positive worker limit")
    queues = []
    for item in jobs:
        job = table(item, "job", "workspace prd config")
        root = (base / string(job.get("workspace"), "workspace")).resolve(strict=True)
        paths = []
        for field in ("prd", "config"):
            path = (base / string(job.get(field), field)).resolve(strict=True)
            paths.append(path.relative_to(root))
        prd, config = paths
        plan = read_plan(root / prd)
        policy = resolve_job(root, plan, read_policy(root, config))
        bind_coverage(plan, policy, selected_profile(policy))
        queues.append((root, plan, config, policy, prd))
    budget = data.get("turn_budget")
    if workers != 1:
        if restart or keep:
            raise ValueError("ordered options require one worker")
        return dispatch(queues, workers, budget)

    import fcntl
    from hashlib import sha256
    from uuid import UUID

    from scout_runner.execution.reconcile import resume

    if budget is not None:
        required = sum(
            policy.max_turns * max(1, sum(not s.inherited for s in plan.stories))
            for _, plan, _, policy, _ in queues
        )
        if type(budget) is not int or budget < required:
            raise ValueError("turn budget exceeded")
    roots = [queue[0] for queue in queues]
    if len(set(roots)) != len(roots):
        raise ValueError("duplicate workspace")
    digest = sha256(raw)
    for root, _plan, config, policy, prd in queues:
        for path in (root, root / prd, root / config, root / policy.policy):
            digest.update(str(path).encode() + b"\0")
            if path != root:
                digest.update(sha256(path.read_bytes()).digest())

    cursor = manifest.with_name(manifest.name + ".cursor.json")
    with manifest.open() as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        state = dict(inputs=digest.hexdigest(), index=0, children=[], results=[])
        if restart:
            saved = json.loads(cursor.read_text())
            if saved["inputs"] != state["inputs"]:
                raise ValueError("batch inputs changed")
            state = saved

        def save():
            temp = cursor.with_suffix(".tmp")
            temp.write_text(json.dumps(state))
            temp.replace(cursor)

        def started(run_id):
            state["children"].append(str(run_id))
            save()

        state["jobs"] = []
        for root in roots:
            ref = subprocess.run(
                ["git", "-C", str(root), "branch", "--show-current"],
                capture_output=True,
                text=True,
            ).stdout.strip()
            if not ref:
                ref = subprocess.run(
                    ["git", "-C", str(root), "rev-parse", "HEAD"],
                    capture_output=True,
                    text=True,
                ).stdout.strip()
            state["jobs"].append([str(root), ref or "unversioned"])
        save()
        for index, queue in enumerate(queues):
            root = queue[0]
            ref = state["jobs"][index][1]
            print(f"job {index + 1} {root} {ref or 'unversioned'}", flush=True)
            if index < state["index"]:
                code = state["results"][index]
            else:
                if index < len(state["children"]):
                    code = resume(root, UUID(state["children"][index]))
                else:
                    code = dispatch([queue], 1, started=started)
                if code == 130:
                    print("cancelled")
                    return code
                state["results"].append(code)
                state["index"] += 1
                save()
            print(state["children"][index], "failed" if code else "completed")
            if code and not keep:
                return code
        return next((code for code in state["results"] if code), 0)


def dispatch(queues, workers, budget=None, *, announce=False, started=None):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from scout_runner.coverage import selected_profile
    from scout_runner.storage.journal import schedule as schedule_runs

    assignments = []
    for root, plan, config, policy, _ in queues:
        if policy.workers != 1:
            raise ValueError("single plans require workers = 1")
        pending = sum(not story.inherited for story in plan.stories)
        assignments.append(
            (
                root,
                new_run(plan, root / config, policy),
                policy.max_turns * max(1, pending),
            )
        )

    stop = Event()

    def worker(pair):
        journal, (root, plan, config, policy, plan_path) = pair
        if stop.is_set():
            return 130
        original_path = plan_path
        plan_path = root / original_path
        with journal.transition(
            "inputs",
            "inputs",
            json.dumps(
                dict(
                    plan=str(plan_path.absolute()),
                    prd_path=str(original_path),
                    stories=[dict(id=s.id, title=s.title) for s in plan.stories],
                    config=str(root / config),
                    timeout_seconds=policy.timeout_seconds,
                    sources=policy.sources,
                    iterations=policy.iterations,
                    default_provider=policy.provider,
                    caps=f"policy {policy.max_turns} turns "
                    f"{policy.timeout_seconds}s attempt "
                    f"{policy.run_timeout_seconds}s run",
                    workspace=str(root),
                    inherited=[s.id for s in plan.stories if s.inherited],
                    dependencies={s.id: sorted(s.depends_on) for s in plan.stories},
                    gate_ids=[g.id for g in selected_profile(policy).gates],
                    source_hash=plan.source_hash,
                    task_range=plan.task_range,
                    choice=policy.choice,
                    queue=[[s.id, s.title] for s in plan.stories if not s.inherited],
                    repositories={
                        name: [
                            key
                            for key, scope in policy.stories
                            if any(path.is_relative_to(repo) for path in scope.editable)
                        ]
                        for name, repo in policy.repositories
                    },
                    blockers=schedule(plan)["blockers"],
                )
            ).encode(),
        ):
            pass

        if len(queues) == 1 and announce:
            import os

            print(f"Scout run {journal.run_id}", flush=True)
            with open(os.devnull, "w") as sink:
                for stream in (sys.stdout, sys.stderr):
                    os.dup2(sink.fileno(), stream.fileno())
        if started:
            started(journal.run_id)
        if not plan.ready(frozenset(), frozenset()):
            return 0
        return drive(journal, plan, config, policy, set(), 0, stop)

    if budget is None:
        budget = sum(turns for _, _, turns in assignments)
    if type(budget) is not int:
        raise ValueError("expected integer turn budget")
    for root, *_ in queues:
        initialize_workspace_directory("scout-runner", root)
    with schedule_runs(
        tuple(assignments), workers=len(queues), turn_budget=budget
    ) as journals:
        pairs = tuple(zip(journals, queues, strict=True))
        if len(pairs) == 1:
            return worker(pairs[0])
        # Hold every workspace fence while the pool bounds active writers.
        with ThreadPoolExecutor(max_workers=workers) as pool:
            try:
                results = list(pool.map(worker, pairs))
            except KeyboardInterrupt:
                stop.set()
                return 130
        return next((code for code in results if code), 0)


def new_run(plan, config, policy):
    from datetime import UTC, datetime, timedelta
    from hashlib import sha256

    from scout_runner.storage.journal import Run

    now = datetime.now(UTC)
    return Run(
        plan.source_hash,
        sha256(config.read_bytes()).hexdigest(),
        now.isoformat(),
        (now + timedelta(seconds=policy.run_timeout_seconds)).isoformat(),
        "active",
    )


def persisted_iterations(snapshot):
    for event in reversed(snapshot["events"]):
        if event["type"] == "inputs" or event["type"].startswith("budget."):
            return json.loads(event["payload"]).get("iterations", 0)
    return 0


def exhausted(story):
    print(json.dumps(dict(reason="iteration_limit", resumable=True, next_story=story)))
    return 3


def drive(journal, plan, config, policy, accepted, offset, stop=None):
    from contextlib import ExitStack

    with ExitStack() as activity:
        return _drive(journal, plan, config, policy, accepted, offset, stop, activity)


def _drive(journal, plan, config, policy, accepted, offset, stop, stack):
    import asyncio
    import os
    import uuid
    from datetime import UTC, datetime
    from hashlib import sha256
    from uuid import uuid4

    from code_scout.verification.contracts import Applicability
    from scout_runner.assignment import render_assignment
    from scout_runner.coverage import selected_profile
    from scout_runner.evidence.admission import admit
    from scout_runner.evidence.completion import complete
    from scout_runner.execution.supervisor import Observation, supervise
    from scout_runner.prompt import load_template
    from scout_runner.providers.codex_usage import SessionUsage
    from scout_runner.providers.display import transcript
    from scout_runner.runtime.decisions import Turn
    from scout_runner.runtime.events import Checks
    from scout_runner.storage.journal import IterationExhausted, read_status
    from scout_runner.tokens import counts

    root = Path(journal.snapshot()["runs"][0]["workspace"])
    template = load_template(root)
    ready = plan.ready(frozenset(accepted), frozenset())

    def cancelled():
        return (stop is not None and stop.is_set()) or read_status(
            root, uuid.UUID(journal.run_id)
        )["cancel_requested"]

    from scout_runner.storage.activity import Activity

    activity = None

    async def watch(command, **kwargs):
        nonlocal meter
        loop = asyncio.get_running_loop()
        next_poll = 0
        task = asyncio.create_task(supervise(command, **kwargs))
        try:
            while not task.done():
                if cancelled():
                    task.cancel()
                    break
                if adapter is codex and state.session and loop.time() >= next_poll:
                    meter = meter or SessionUsage(state.session, root)
                    usage = await asyncio.to_thread(meter.poll)
                    if usage and not state.usage:
                        activity.data.update(
                            token_launch=activity.launch, tokens=counts(usage)
                        )
                    next_poll = loop.time() + 0.5
                await asyncio.wait([task], timeout=0.1)
            return await task
        finally:
            task.cancel()

    try:
        snapshot = journal.snapshot()
        limit = persisted_iterations(snapshot)
        spent = len(snapshot["turns"])
        from scout_runner.storage.journal import pause_control

        while ready:
            if cancelled():
                return 130
            story = ready[0]
            limit = persisted_iterations(journal.snapshot())
            if limit and spent >= limit:
                return exhausted(story.id)
            state = pause_control(journal, "boundary")
            if state != "active":
                return 130 if state == "cancelled" else 0
            if activity is None:
                activity = stack.enter_context(Activity(journal))
            activity.set("admission", story.id)
            repair = previous = None
            history = [
                event
                for event in journal.snapshot()["events"]
                if event["type"] == "repair.ready"
                and json.loads(event["payload"])["story"] == story.id
            ]
            if history:
                row = next(
                    row
                    for row in journal.snapshot()["stories"]
                    if row["story_id"] == story.id
                )
                session, attempt = row["session_id"], row["attempt_id"]
                repair = json.loads(history[-1]["payload"])["repair"]
                previous = (repair["candidate"], repair["diagnostics"])
            else:
                session, attempt = admit(journal, config, plan)
            scope = dict(policy.stories)[story.id]
            for index in range(len(history), policy.max_turns):
                # A repair has its own resumable checkpoint before the next launch.
                if index > len(history):
                    state = pause_control(journal, "boundary")
                    if state != "active":
                        return 130 if state == "cancelled" else 0
                if cancelled():
                    return 130
                limit = persisted_iterations(journal.snapshot())
                if limit and spent >= limit:
                    return exhausted(story.id)
                spent += 1
                name = scope.providers[min(index, len(scope.providers) - 1)]
                adapter = PROVIDERS[name]
                executable = dict(policy.providers)[name]
                report = probe(name, executable)
                if not report["available"]:
                    print(report["error"], file=sys.stderr)
                    return 2
                prompt = render_assignment(
                    story,
                    policy,
                    root / ".agents/skills",
                    (root / config, policy.policy),
                    session_id=session,
                    change_id=attempt,
                    remaining_turns=policy.max_turns - index,
                    repair=repair,
                    remaining_seconds=policy.timeout_seconds,
                    max_bytes=131072,
                    plan=plan,
                    accepted=accepted,
                    template=template,
                )
                launch = uuid4()
                turn = Turn(
                    providers=scope.providers,
                    max_turns=policy.max_turns,
                    launches=0,
                    time_remaining=True,
                    applicability=Applicability.MATCHES,
                    preflight=Checks(()),
                    required_ids=tuple(g.id for g in selected_profile(policy).gates),
                )
                provider, deadline = journal.reserve(
                    story.id,
                    launch,
                    policy,
                    turn,
                    report["version"],
                    sha256(prompt).hexdigest(),
                    datetime.now(UTC),
                )
                if provider != name:
                    raise ValueError("provider mismatch")
                state = adapter.Turn()
                meter = None
                activity.begin(launch)
                activity.stream("prompt")(prompt)
                display = activity.stream("provider")

                def decode(line, adapter=adapter, activity=activity, display=display):
                    nonlocal state
                    activity.output()
                    state, event = adapter.decode(state, line)
                    if getattr(state, "usage", None):
                        activity.data.update(
                            token_launch=activity.launch, tokens=counts(state.usage)
                        )
                    if event is not None:
                        record = json.loads(line)
                        item = record.get("item")
                        if isinstance(item, dict):
                            node = item.get("id")
                            parent = item.get("parent_id")
                            if isinstance(node, str):
                                activity.stream("trace")(
                                    json.dumps(
                                        [
                                            node[:80],
                                            str(parent or "")[:80],
                                            str(item.get("type") or event.value)[:80],
                                        ]
                                    ).encode()
                                )
                        for fragment in transcript(record, event):
                            display(fragment.encode())
                    return event

                activity.set("provider", story.id, name, "unknown")
                code = asyncio.run(
                    watch(
                        launch_command(adapter.command(executable), policy.choice),
                        cwd=root,
                        member_roots=tuple(dict(policy.repositories).values()),
                        journal=Path(activity.path),
                        pause=activity.pause,
                        env=dict(os.environ),
                        prompt=prompt,
                        timeout=(deadline - datetime.now(UTC)).total_seconds(),
                        decode=decode,
                        emit=lambda event: None,
                        dispatched=lambda pid, key=launch: journal.dispatched(key, pid),
                    )
                )
                usage = getattr(state, "usage", None)
                if adapter is codex and state.session and not usage:
                    usage = (meter or SessionUsage(state.session, root)).poll()
                outcome = adapter.classify(state, code)
                with journal.transition(f"exit.{launch}", "turn.result") as cursor:
                    cursor.execute(
                        "UPDATE turns SET outcome=?,ended=?,"
                        "provider_session=?,cost_usd=?,usage=? WHERE launch_id=?",
                        (
                            outcome.value,
                            datetime.now(UTC).isoformat(),
                            state.session,
                            getattr(state, "cost_usd", None),
                            json.dumps(usage),
                            str(launch),
                        ),
                    )
                activity.set("verification", story.id)
                if cancelled():
                    return 130
                if outcome is not Observation.COMPLETED:
                    return 1
                failure = complete(journal, config, story.id)
                if failure is True:
                    break
                if failure is False:
                    return 1
                fingerprint = (failure["candidate"], failure["diagnostics"])
                if fingerprint == previous:
                    return 1
                previous = fingerprint
                repair = dict(
                    **failure,
                    prior_strategy=dict(
                        provider=name,
                        session=state.session,
                        assignment_sha256=sha256(prompt).hexdigest(),
                    ),
                )
                with journal.transition(
                    f"repair.{launch}",
                    "repair.ready",
                    json.dumps(dict(story=story.id, repair=repair)).encode(),
                ):
                    pass
            else:
                return 1
            accepted.add(story.id)
            ready = plan.ready(frozenset(accepted), frozenset())
        if pause_control(journal, "boundary") != "active":
            return 130 if cancelled() else 0
        if len(accepted) != sum(not s.inherited for s in plan.stories):
            return 3
        if activity is None:
            activity = stack.enter_context(Activity(journal))
        activity.set("verification")
        return 0 if complete(journal, config) else 1
    except IterationExhausted:
        return exhausted(story.id)
    except (KeyboardInterrupt, asyncio.CancelledError):
        return 130
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 3
    except Exception as exc:
        print(exc, file=sys.stderr)
        return 4
    finally:
        for row in journal.snapshot()["events"][offset:]:
            print(
                json.dumps(dict(row, payload=json.loads(row["payload"] or b"{}"))),
                flush=True,
            )


if __name__ == "__main__":
    sys.exit(main())
