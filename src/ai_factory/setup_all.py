"""Read-only workspace setup preview."""

import os
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path

from code_scout.core.errors import ConfigError
from code_scout.workspace.config import (
    WorkspaceConfig,
    load_workspace_config,
    render_workspace_config,
)
from review_scout.consent import select
from scout_core.storage import (
    OWNED,
    components,
    initialize_workspace_directory,
    storage_path,
)


def plan_setup(
    workspace: Path,
    *,
    prd=None,
    draft=None,
    runner_only=False,
    selected=None,
    staged_policy=None,
) -> dict:
    root = workspace.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Expected a workspace directory")
    if runner_only:
        return {"scout-runner": _plan(root, "scout-runner", prd, draft, staged_policy)}
    return {
        tool: _plan(root, tool, prd, draft, staged_policy)
        for tool in ("factory", "code-scout", "review-scout", "scout-runner")
        if selected is None or tool in selected
    }


def _plan(root, tool, prd, draft, staged_policy):
    target = root.joinpath(*components(tool))
    plan = dict(path=target, actions=[], diagnostics=[], source="built-in", defaults={})
    try:
        path = storage_path(tool, workspace=root)
        plan["path"] = path
        if path != target:
            plan["diagnostics"].append("Migration required before writes")
        elif (
            path.exists()
            and not path.is_dir()
            or not target.parent.is_dir()
            and target.parent.exists()
        ):
            raise ValueError
        elif not path.exists():
            plan["actions"].append("create-directory")

        if tool == "scout-runner":
            _runner(root, plan, prd, draft, staged_policy)
        elif tool == "code-scout":
            config = storage_path(tool, "config.yaml", workspace=root)
            plan["config"] = config
            plan["digest"] = _digest(config)
            if config.exists():
                if not config.is_file():
                    raise ValueError
                settings = load_workspace_config(root)
                plan["source"] = "persisted"
                plan["actions"].append("preserve-config")
            else:
                settings = WorkspaceConfig()
                if path == target:
                    plan["actions"].append("create-config")
                    plan["content"] = render_workspace_config()
            plan["defaults"] = {
                "repositories": len(settings.repositories),
                "source_max_bytes": settings.source_retention.max_bytes,
            }
        elif tool == "review-scout":
            plan["defaults"] = dict(
                mode="deterministic", llm=select() is not None, allow_remote=False
            )
        else:
            existing = [name for name in OWNED[tool] if (path / name).exists()]
            plan["preserve"] = existing
            plan["inputs"] = {
                path / name: _digest(path / name)
                for name in OWNED[tool]
                if not (path / name).is_dir()
            }
            if existing:
                plan["source"] = "persisted"
            else:
                plan["reviewed_steps"] = ["factory init plan", "factory init apply"]
    except (ValueError, OSError, ConfigError, RecursionError):
        plan.update(
            actions=[],
            source="invalid",
            diagnostics=["Invalid storage or configuration"],
        )
    return plan


def _runner(root, plan, prd, draft, staged_policy):
    import shlex
    import shutil

    from scout_runner.coverage import bind_coverage, selected_profile
    from scout_runner.policy import read_policy
    from scout_runner.setup import (
        SetupDraft,
        load_setup_draft,
        render_policy,
        render_verification,
        scoped_path,
    )
    from scout_runner.stories import read_plan
    from scout_runner.wizard import installed_skills, provider_defaults

    folder = plan["path"]
    config = folder / "runner.toml"
    verification = folder / "verification.toml"
    native_config = config
    if not os.path.lexists(config):
        config = root / "runner.toml"
    existing = os.path.lexists(config)
    partial = os.path.lexists(verification)
    missing = []
    diagnostics = plan["diagnostics"]
    plan.update(
        status="needs_configuration",
        missing=missing,
        next_command=f"cd {shlex.quote(str(root))} && "
        f"scout-runner setup --prd {shlex.quote(str(prd or 'tasks/prd.json'))}",
    )
    provider, iterations = provider_defaults()
    skills = installed_skills(root, lambda *_: None)
    plan["defaults"] = dict(provider=provider, iterations=iterations, skills=skills)
    if not skills:
        diagnostics.append(f"Install project skills in {root / '.agents/skills'}")
        missing.append("skills")
    file = scoped_path(root, str(prd) if prd is not None else "tasks/prd.json")
    plan["inputs"] = {
        file: _digest(file),
        native_config: _digest(native_config),
        config: _digest(config),
        verification: _digest(verification),
    }
    if draft is not None and not isinstance(draft, SetupDraft):
        source = scoped_path(root, str(draft))
        plan["inputs"][source] = _digest(source)
    stories = None
    try:
        stories = read_plan(file)
    except (ValueError, OSError):
        if prd is not None or draft is not None:
            raise ValueError("Invalid PRD") from None
        missing.append("prd")
    content = None
    if draft is not None:
        if isinstance(draft, SetupDraft):
            if draft.workspace != root or draft.plan != stories:
                raise ValueError("Runner inputs changed")
            settings = draft
        else:
            settings = load_setup_draft(root, stories, draft)
        content = {
            "runner.toml": staged_policy or render_policy(settings),
            "verification.toml": render_verification(settings),
        }
        provider = settings.provider
    if existing or partial:
        plan.update(
            source="persisted",
            preserve=[p for p in (config, verification) if os.path.lexists(p)],
        )
        plan["actions"].append("preserve-config")
        if not existing:
            missing.append("runner.toml")
            return
        try:
            policy = read_policy(root, config.relative_to(root))
            profile = selected_profile(policy)
            if stories:
                bind_coverage(stories, policy, profile)
        except (ValueError, OSError) as error:
            missing.append("valid policy pair")
            diagnostics.append(str(error))
            return
        if not set(policy.skills).issubset(skills) and skills:
            missing.append("skills")
        provider = policy.provider
    elif content is None:
        missing.extend(["repository", "editable", "checks", "criteria"])
    elif folder == root.joinpath(*components("scout-runner")):
        plan.update(source="draft", content=content)
        plan["actions"].append("create-policy-pair")
    else:
        missing.append("migration")
    if not shutil.which(provider):
        missing.append("provider")
    if not missing:
        plan["status"] = "ready"


def _digest(path):
    if path.is_symlink():
        raise ValueError("Unsafe setup path")
    return sha256(path.read_bytes()).digest() if path.exists() else None


def _check(root, tool, item):
    folder = root.joinpath(*components(tool))
    if (
        any(
            not note.startswith("Install project skills in ")
            for note in item["diagnostics"]
        )
        or folder != item["path"]
        or storage_path(tool, workspace=root) != folder
        or folder.exists() != ("create-directory" not in item["actions"])
        or folder.exists()
        and not folder.is_dir()
    ):
        raise ValueError(f"Conflicting setup for {tool}")
    for path, digest in item.get("inputs", {}).items():
        if path.resolve() != path or _digest(path) != digest:
            raise ValueError("Setup input changed")
    if tool == "code-scout" and _digest(folder / "config.yaml") != item["digest"]:
        raise ValueError("Configuration changed")


def apply_setup(workspace, selected, plan, *, dry_run=False):
    """Return selected actions. Failures expose completed tools on the exception."""
    root = workspace.resolve(strict=True)
    actions = {tool: list(plan[tool]["actions"]) for tool in selected}
    if actions.get("factory") == ["preserve-center"]:
        del actions["factory"]
    for tool in actions:
        _check(root, tool, plan[tool])
    if dry_run:
        return actions
    completed = []
    for tool in actions:
        item = plan[tool]
        created = {}
        try:
            _check(root, tool, item)
            folder = initialize_workspace_directory(tool, root)
            current = dict(
                item,
                actions=[a for a in actions[tool] if a != "create-directory"],
                inputs=item.get("inputs", {}).copy(),
            )
            files = item.get("content", {})
            if tool == "code-scout" and files:
                files = {"config.yaml": files}
            with _directory(folder, created) as fd:
                for name, content in files.items():
                    components(tool, name)
                    _check(root, tool, current)
                    if not os.path.samestat(folder.stat(), os.fstat(fd)):
                        raise ValueError("Directory changed")
                    data = content.encode()
                    with _exclusive(fd, name) as stream:
                        created[name] = (os.fstat(stream.fileno()), data)
                        stream.write(data)
                    current["inputs"][folder / name] = sha256(data).digest()
            completed.append(tool)
        except Exception as error:
            error.completed = tuple(completed)
            raise
    return actions


def _exclusive(fd, name):
    return open(
        name,
        "xb",
        opener=lambda path, flags: os.open(path, flags | os.O_NOFOLLOW, dir_fd=fd),
    )


@contextmanager
def _directory(folder, created):
    fd = os.open(folder, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        yield fd
    except Exception:
        for name, (original, data) in created.items():
            try:
                if os.path.samestat(
                    original, os.stat(name, dir_fd=fd, follow_symlinks=False)
                ):
                    with open(
                        name,
                        "rb",
                        opener=lambda p, flags: os.open(
                            p, flags | os.O_NOFOLLOW, dir_fd=fd
                        ),
                    ) as stream:
                        if stream.read() == data:
                            os.unlink(name, dir_fd=fd)
            except OSError:
                continue
        raise
    finally:
        os.close(fd)


def setup_command(values):
    import json

    from ai_factory.setup_state import SetupSession

    root = Path(values.get("workspace", "."))
    preview = values.get("dry-run", False)
    rows = []
    failed = False
    try:
        root = root.resolve(strict=True)
        draft = values.get("runner-draft")
        if draft and Path(draft).is_absolute():
            raise ValueError
        session = SetupSession(root, plan_setup, apply_setup)
        session.edit("prd", values.get("prd"))
        session.edit("runner-draft", draft)
        plan = session.preview()
        if "center" in values:
            center = Path(values["center"])
            if center != root / ".evidence-scout/factory" and center.is_dir():
                plan["factory"].update(path=center, actions=["preserve-center"])
        for tool, item in plan.items():
            rows.append(
                dict(
                    tool=tool,
                    path=str(item["path"]),
                    actions=item["actions"],
                    preserved=list(map(str, item.get("preserve", []))),
                    status="invalid"
                    if any(
                        not note.startswith("Install project skills in ")
                        for note in item["diagnostics"]
                    )
                    else item.get("status", "ready"),
                    missing=item.get("missing", []),
                    next_steps=item.get("reviewed_steps", [])
                    or ([item["next_command"]] if item.get("missing") else []),
                )
            )
        if preview:
            apply_setup(root, plan, plan, dry_run=True)
        else:
            session.confirm()
    except (OSError, ValueError, RuntimeError) as error:
        failed = True
        for row in rows:
            if row["tool"] not in getattr(error, "completed", ()):
                row["status"] = "invalid" if row["status"] == "invalid" else "blocked"
    result = dict(workspace=str(root), dry_run=preview, tools=rows, success=not failed)
    if failed:
        result["error"] = "Check setup inputs, storage conflicts and write permissions."
    if preview and not failed:
        from ai_factory.commands.centers import setup_offer

        result["recommendation"] = setup_offer(root)
    if values.get("json"):
        result["repositoryScope"] = str(root)
        print(json.dumps(result))
    else:
        print("Repository scope", root, "Preview" if preview else "Apply")
        if "recommendation" in result:
            offer = result["recommendation"]
            print("Recommended center", offer["center"] or "Select a root manually")
            for checkout in offer["checkouts"]:
                print("Selected" if checkout in offer["selected"] else "Optional", checkout)
            for diagnostic in offer["diagnostics"]:
                print("Discovery", diagnostic)
        for row in rows:
            print(
                row["tool"],
                row["path"],
                row["status"],
                *row["actions"],
                *row["preserved"],
            )
            if row["missing"]:
                print("Missing optional inputs:", ", ".join(row["missing"]))
            for step in row["next_steps"]:
                print(step)
        if failed:
            print(result["error"])
    return int(failed)


def launch_wizard(root, prd, *, runner_only=False, dry_run=False):
    import sys

    from .setup_state import SetupSession

    guidance = "Setup requires a TTY and Textual (install code-scout[tui])."
    if not runner_only:
        guidance += " For unattended setup use factory setup --all."
    try:
        if not (sys.stdin and sys.stdin.isatty() and sys.stdout.isatty()):
            print(guidance, file=sys.stderr)
            return 2
        from .setup_tui import WorkspaceWizard

        session = SetupSession(
            root.resolve(), plan_setup, apply_setup, runner_only=runner_only
        )
        session.edit("prd", prd)
        result = WorkspaceWizard(session, dry_run=dry_run).run()
        if result:
            print(result)
        return 0
    except ImportError:
        print(guidance, file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
