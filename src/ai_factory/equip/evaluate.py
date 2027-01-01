from contextlib import ExitStack
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from stat import S_ISREG

from ..evaluation.models import Identity
from ..evaluation.skillevaluator import ProbeError, probe
from ..evaluation.snapshot import stage
from ..evaluation.storage import evaluate_run
from ..utils.scope import Boundaries, ScopeError
from .inspect_skills import scan_project
from .pack_images import FILE_MODE, resolve_pack


@dataclass(frozen=True)
class Target(Identity):
    source: Path | None = field(default=None, repr=False)
    files: dict[str, tuple[bytes, int]] = field(
        default_factory=dict, repr=False, hash=False
    )


def resolve_targets(workspace, *, skill=None, path=None, pack=None):
    if pack is not None:
        if skill is not None or path is not None:
            raise ValueError("Select a pack alone")
        return bundle_targets(resolve_pack(pack))
    if skill is not None and path is not None:
        raise ValueError("Select either a skill or a path")
    with Boundaries() as stack:
        if path is not None:
            if not path:
                raise ValueError("Empty path")
            try:
                candidate = Path(path).absolute()
                directory = stack.directory()
                for part in candidate.parts[1:]:
                    if part == "..":
                        directory = directory.parent or directory
                    else:
                        directory = stack.directory(directory, part)
                document = directory.entry("SKILL.md")
            except (ScopeError, OSError, RuntimeError) as error:
                raise ValueError("Cannot open explicit skill directory") from error
            if document is None or not S_ISREG(document.st_mode):
                raise ValueError("Expected regular SKILL.md")
            source = directory.path
            alias = sha256(bytes(source)).hexdigest()[:16]
            return [
                Target(
                    f"external-{alias}", Path(path).absolute().name, "external", source
                )
            ]

        targets = []
        for row in scan_project(stack, workspace):
            if "error" in row:
                raise ValueError(row["error"])
            if skill is None or skill == row["id"]:
                source = Path(row["origin"])
                location = source.relative_to(Path(workspace).absolute()).as_posix()
                targets.append(Target(location, row["id"], "project", source))
        if not targets:
            raise ValueError("No matching project skills")
        if skill is not None and len(targets) > 1:
            raise ValueError("Ambiguous skill: " + ", ".join(t.origin for t in targets))
        return targets


DEFAULT_CONFIG = sha256(b"factory-tier-1-default").hexdigest()


def evaluate_staged(
    workspace,
    candidates,
    *,
    refresh=False,
    evaluated_install=True,
    override=None,
    search=None,
    timeout=180,
    cancel=None,
    configuration_digest=DEFAULT_CONFIG,
    sources=(),
):
    """Publish evidence while the caller retains ownership of staged trees."""
    ordered = sorted(candidates, key=lambda item: item.snapshot.identity.origin)
    if not ordered or len({item.snapshot.identity for item in ordered}) != len(ordered):
        raise ValueError("Expected distinct evaluation targets")
    trees = [item.skill for item in ordered]
    failure = None
    try:
        tool = probe([*sources, *trees], override, search=search, cancel=cancel)
    except (ProbeError, OSError, RuntimeError) as error:
        tool = None
        failure = str(error) if isinstance(error, ProbeError) else "probe_failed"
        if cancel and cancel.is_set():
            failure = "cancelled"
    return evaluate_run(
        Path(workspace),
        ordered,
        tool,
        configuration_digest=configuration_digest,
        refresh=refresh,
        evaluated_install=evaluated_install,
        timeout=timeout,
        cancel=cancel,
        probe_failure=failure,
    )


def evaluate(workspace, *, skill=None, path=None, pack=None, tier=1, **options):
    if tier != 1:
        raise ValueError("Only Tier 1 is supported")
    workspace = Path(workspace)
    targets = resolve_targets(workspace, skill=skill, path=path, pack=pack)
    with ExitStack() as stack:
        candidates = [
            stack.enter_context(stage(target, workspace)) for target in targets
        ]
        return evaluate_staged(
            workspace,
            candidates,
            sources=[t.source for t in targets if t.source],
            evaluated_install=False,
            **options,
        )


def bundle_targets(bundles):
    return [
        Target(
            "bundled",
            name,
            "bundled",
            files={
                relative: (content, FILE_MODE)
                for relative, content in sorted(image.items())
            },
        )
        for name, image in bundles.items()
    ]
