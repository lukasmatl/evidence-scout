"""Install verified skill bundles in an agent discovery directory."""

import json
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path
from shutil import rmtree
from tempfile import TemporaryDirectory

from ..resources.asset_store import AssetError
from ..utils.diagnostics import diagnostic
from .pack_images import FILE_MODE, resolve_pack


def install_skills(options, evaluation=None):
    diagnostics = []
    if options.get("evaluate") and options.get("scope") != "project":
        return [
            diagnostic("evaluation-scope", "Evaluation requires project scope.", 2)
        ], None
    root = Path(options["workspace"]) if "workspace" in options else Path.home()
    destination = root / ".agents" / "skills"
    created = []
    try:
        if not root.is_dir():
            raise ValueError(f"Missing workspace: {root}")
        check_destination(destination)
        bundles = resolve_pack(options["pack"])
        differences = []
        pending = pending_skills(destination, bundles, differences=differences)
        if differences and not options.get("force"):
            paths = ", ".join(str(destination / name) for name in differences)
            raise ValueError(f"Existing skill differs: {paths}. Use --force to replace.")
        with ExitStack() as stack:
            images = {}
            if options.get("evaluate"):
                from ..evaluation.snapshot import stage, verify
                from .evaluate import bundle_targets, evaluate_staged

                try:
                    candidates = [
                        stack.enter_context(stage(target, root))
                        for target in bundle_targets(bundles)
                    ]
                    run = evaluate_staged(
                        root, candidates, refresh=True, evaluated_install=True
                    )
                    intact = all(verify(item) for item in candidates)
                    summary = json.loads((run / "summary.json").read_bytes())
                    findings = json.loads((run / "findings.json").read_bytes())[
                        "targets"
                    ]
                    for target in summary["targets"]:
                        target["findings"] = findings[target["targetId"]]
                        decision = target["decision"]
                        if decision != "pass":
                            kind = target["failureKind"] or decision
                            code = {"warn": 0, "block": 2}.get(decision, 4)
                            diagnostics.append(
                                diagnostic(kind, f"{target['origin']}: {kind}", code)
                            )
                    if evaluation is not None:
                        evaluation.update(summary)
                    if not intact:
                        return [
                            diagnostic(
                                "evaluation-drift", "Evaluated skill changed.", 4
                            )
                        ], None
                    if summary["decision"] not in ("pass", "warn") or not all(
                        target["installationAllowed"] for target in summary["targets"]
                    ):
                        return diagnostics or [
                            diagnostic("evaluation-denied", "Installation denied.", 4)
                        ], None
                    images = {item.skill.name: item for item in candidates}
                except (OSError, RuntimeError, ValueError, KeyError, TypeError):
                    return [
                        diagnostic(
                            "evaluation-error",
                            "Cannot complete installation evaluation.",
                            4,
                        )
                    ], None

                check_destination(destination)
                if pending_skills(destination, bundles, strict=True, differences=[]) != pending:
                    raise ValueError("Installation plan changed during evaluation")

            if options.get("scope") == "project" and not options.get("dry-run"):
                from scout_core.storage import initialize_workspace_directory

                initialize_workspace_directory("factory", root)
            if pending and not options.get("dry-run"):
                publish(destination, bundles, pending, images, created, differences)
        return diagnostics, dict(
            destination=str(destination),
            skills=pending,
            replacedSkills=differences,
            bundleNames=list(bundles),
            dryRun=bool(options.get("dry-run")),
        )
    except (OSError, ValueError, AssetError) as error:
        for path in created:
            rmtree(path)
        return [diagnostic("skill-install-failed", str(error))], None


def check_destination(destination):
    for folder in (destination.parent, destination):
        if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
            raise ValueError(f"Expected a real directory: {folder}")


def pending_skills(destination, bundles, strict=False, differences=None):
    pending = []
    for name, files in bundles.items():
        target = destination / name
        if target.is_symlink():
            raise ValueError(f"Existing symlink: {target}")
        if not target.exists():
            pending.append(name)
            continue
        if (
            not target.is_dir()
            or any(
                path.is_symlink()
                or (
                    path.is_file()
                    and not (
                        path.relative_to(target) == Path("agents/openai.yaml")
                        and "agents/openai.yaml" not in files
                    )
                    and (
                        files.get(str(path.relative_to(target))) != path.read_bytes()
                        or (strict and path.stat().st_mode & 0o777 != FILE_MODE)
                    )
                )
                for path in target.rglob("*")
            )
            or any(not (target / path).is_file() for path in files)
        ):
            if differences is None:
                raise ValueError(f"Existing skill differs: {target}")
            differences.append(name)
            pending.append(name)

    return pending


def publish(destination, bundles, pending, images, created, differences):
    if not differences:
        copy_pending(destination, bundles, pending, images, created)
        return

    with TemporaryDirectory(dir=destination) as backup, ExitStack() as rollback:
        for name in differences:
            target = destination / name
            saved = Path(backup) / name
            target.rename(saved)
            rollback.callback(saved.rename, target)
        try:
            copy_pending(destination, bundles, pending, images, created)
        except Exception:
            while created:
                rmtree(created.pop())
            raise
        rollback.pop_all()


def copy_pending(destination, bundles, pending, images, created):
    def check_plan():
        if not images:
            return
        check_destination(destination)
        if (
            pending_skills(destination, bundles, strict=bool(images))
            != pending[len(created) :]
        ):
            raise ValueError("Installation plan changed during publication")

    check_plan()
    destination.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination) as staging:
        for name in pending:
            bundle = Path(staging) / name
            if images:
                from ..evaluation.snapshot import verify

                if not verify(images[name]):
                    raise ValueError("Evaluated skill changed before copying")
            for relative, content in bundles[name].items():
                path = bundle / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                if images:
                    content = (images[name].skill / relative).read_bytes()
                with path.open("xb") as stream:
                    stream.write(content)
                path.chmod(FILE_MODE)
        for name in pending:
            source = Path(staging) / name
            target = destination / name
            check_plan()
            if images:
                image = images[name]
                if not verify(image) or not verify(
                    replace(image, skill=Path(staging).resolve() / name)
                ):
                    raise ValueError("Evaluated skill changed before publication")
            if target.exists() or target.is_symlink():
                raise FileExistsError(str(target))
            source.rename(target)
            created.append(target)
