"""Render a reviewed Command Center without publishing any files."""

import re
from pathlib import PurePosixPath

from ..planning.design import document, indexed, logical, reject, resolve, version
from ..resources.asset_store import MANIFEST_SHA256, AssetError, verify_assets
from ..utils.diagnostics import command_result
from ..utils.scope import (
    DEFAULT_CENTER,
    Boundaries,
    ScopeError,
    digest,
    identity,
    path_binding,
    relative,
    validate_destination,
)
from ..utils.serialization import encode, parse_json

FOUNDATION_LOCK = "562763a852090bb3e843efaea1409d5a7e053ccd8fe3832d60da867d46df00b1"
SECTIONS = {
    "Entry points": (
        "package-manifest",
        "start-script-declared",
        "dev-script-declared",
        "instructions",
    ),
    "Conventions": (
        "instructions",
        "typescript-config",
        "runtime-config",
        "dependency-lock",
        "test-script-declared",
        "lint-script-declared",
        "typecheck-script-declared",
    ),
    "Architecture": (
        "package-manifest",
        "typescript-config",
        "dotnet-project",
        "dotnet-sdk-config",
    ),
}


def knowledge(findings_by_repo):
    lines = [
        "# Repository knowledge",
        "",
        "Revisions below identify assessed evidence, including "
        "available source hashes.",
        "Runtime behavior and repository architecture beyond these "
        "signals need owner confirmation.",
        "",
    ]
    for repo, findings in findings_by_repo.items():
        lines.extend(
            [
                f"## {repo}",
                "",
                f"Evidence revision `sha256:{digest(encode(findings))}`.",
                "",
            ]
        )
        hashes = {f["sourcePath"]: f["sha256"] for f in findings if "sha256" in f}
        for section, codes in SECTIONS.items():
            lines.extend([f"### {section}", ""])
            sources = sorted(
                {(f["sourcePath"], f["code"]) for f in findings if f["code"] in codes}
            )
            for path, code in sources:
                suffix = f" · `sha256:{hashes[path]}`" if path in hashes else ""
                lines.append(f"- `{path}` — {code.replace('-', ' ')}{suffix}.")
            if not sources:
                lines.append("Confirm this information with the repository owner.")
            lines.append("")
    return "\n".join(lines)


def file_record(path, content):
    return dict(path=path, action="create", content=content, sha256=digest(content))


def write_manifest(files, directories):
    parents = {".", *directories}
    paths = set()
    for file in files:
        path = file["path"]
        if not relative(path) or path in paths or file["action"] != "create":
            reject(
                "invalid-scaffold", "Rendered file paths must be unique and relative."
            )
        if digest(file["content"]) != file["sha256"]:
            reject("invalid-scaffold", "Rendered file content does not match its hash.")
        paths.add(path)
    for path in paths | parents:
        parents.update(str(parent) for parent in PurePosixPath(path).parents)
    if paths & parents:
        reject("invalid-scaffold", "Rendered files and directories overlap.")
    return sorted(
        [
            dict(path=f["path"], action="create", sha256=f["sha256"], mode=0o644)
            for f in files
        ]
        + [
            dict(path=p, action="mkdir", mode=0o700 if p == "." else 0o755)
            for p in parents
        ],
        key=lambda row: row["path"],
    )


def validate_ofs(factory, worker, mapped):
    """Validate the fixed Foundation OFS 0.1 scaffold and its references."""
    workspace_id = factory["name"]
    repos = factory["repositories"]
    blueprint = factory["blueprint"]
    expected = [dict(owner=workspace_id, name=name) for name in mapped]
    identities = [dict(owner=r["owner"], name=r["name"]) for r in repos]
    stage = blueprint["stages"].get("inspect", {})
    if (
        factory["schemaVersion"] != "0.1"
        or not logical(workspace_id)
        or not all(logical(name) for name in mapped)
        or identities != expected
        or factory["codeForges"] != ["github"]
        or any(r["deferred"] is not True for r in repos)
        or factory["workerDefaults"] != {"model": "unconfigured"}
        or worker["workerRole"] != "foreman"
        or "spawnableBy" in worker
        or worker["requiredRepos"] != identities
        or blueprint["worker"] != "foreman"
        or blueprint["start"] != {"to": "inspect"}
        or set(blueprint["stages"]) != {"inspect"}
        or stage.get("worker") != "foreman"
        or stage.get("to") != "end"
        or not isinstance(stage.get("prompt"), str)
        or not stage["prompt"].strip()
    ):
        reject(
            "invalid-rendered-ofs",
            "The preview failed pinned OFS configuration validation.",
            4,
        )


def validate_delivery(design):
    repos = set(design["core"]["repositoryIds"])
    files = {f["path"] for f in design["fileDiff"]}
    checks = {}
    tasks = {}
    for check in design["deliveryGates"]["checks"]:
        key, repo = check["id"], check["repository"]
        if key in checks or repo not in repos or not key.startswith(repo + "/"):
            reject("invalid-scaffold", "Invalid delivery check identity.")
        if "runbook" in check and check["runbook"] not in files:
            reject("invalid-scaffold", "A delivery check refers to a missing runbook.")
        checks[key] = repo
    for file in design["fileDiff"]:
        if not file["path"].endswith("/backlog/tasks.json"):
            continue
        repo = file["path"].split("/")[1]
        for task in parse_json(file["content"])["tasks"]:
            key = task["id"]
            if (
                key in tasks
                or repo not in repos
                or task["scope"] != [repo]
                or not key.startswith(repo + "/")
                or any(checks.get(c) != repo for c in task["checkIds"])
            ):
                reject("invalid-scaffold", "Invalid task identity or check reference.")
            tasks[key] = task
    pending = dict(tasks)
    completed = set()
    while pending:
        ready = {
            key for key, task in pending.items() if set(task["dependsOn"]) <= completed
        }
        if not ready:
            reject("task-dag", "Draft tasks have invalid dependencies or cycles.")
        completed.update(ready)
        for key in ready:
            del pending[key]
    for coverage in design["deliveryGates"]["requiredCoverage"]:
        task = tasks.get(coverage["taskId"])
        if (
            task is None
            or coverage["repository"] not in task["scope"]
            or coverage["checkIds"] != task["checkIds"]
            or coverage["criterion"]
            not in {c["id"] for c in task["acceptanceCriteria"]}
        ):
            reject("invalid-scaffold", "Required coverage has unresolved references.")


def render(values, diagnostics, *, publication=False):
    if values.get("template") or not values.get("design"):
        reject(
            "reviewed-design-required",
            "Provide a scoped assessment and its reviewed design for init preview.",
            3,
        )
    destination = values.get("destination", DEFAULT_CENTER)
    if destination != DEFAULT_CENTER and not logical(destination):
        reject(
            "unsafe-destination",
            "Use a logical sibling directory name for the Command Center.",
        )
    workspace = values.get("workspace", ".")
    with Boundaries() as stack:
        root = stack.open_workspace(workspace)
        binding = dict(
            pathSha256=path_binding(workspace), directory=list(identity(root.stat))
        )
        envelope, reviewed_hash = document("reviewed design", values["design"])
        version(envelope, "design envelope", "schemaVersion")
        reviewed = envelope.get("design")
        if (
            envelope.get("command") != "design plan"
            or envelope.get("exitCode") != 0
            or not isinstance(reviewed, dict)
        ):
            reject("invalid-reviewed-design", "Provide a completed design plan.")
        version(reviewed, "reviewed design")
        if not values.get("assessment") or not values.get("mapping"):
            reject("invalid-init-input", "Review the init input documents.")
        assessment = document("assessment", values["assessment"])
        mapping = document("mapping", values["mapping"])
        if (
            reviewed["inputs"]["assessment"] != assessment[1]
            or reviewed["inputs"]["mapping"] != mapping[1]
        ):
            reject(
                "stale-design-input",
                "Review a fresh design for the supplied assessment and mapping.",
                3,
            )
        mapped = indexed(mapping[0], "mapping")

        def occupied():
            if destination != DEFAULT_CENTER:
                return root.entry(destination) is not None
            if root.entry(".evidence-scout") is None:
                return False
            return stack.directory(root, ".evidence-scout").entry("factory") is not None

        validate_destination(destination, [row["path"] for row in mapped.values()])
        if not publication and occupied():
            reject(
                "init-destination-occupied",
                f'The destination "{destination}" is occupied.',
            )
        result = resolve(
            values, diagnostics, reviewed=reviewed, inputs=(assessment, mapping)
        )
        if not result:
            return None
        design = result["design"]
        fields = (
            "catalog",
            "core",
            "repositories",
            "selection",
            "fileDiff",
            "deliveryGates",
        )
        if any(reviewed.get(key) != design[key] for key in fields) or any(
            reviewed["inputs"].get(key) != design["inputs"][key]
            for key in ("selection", "scope")
        ):
            reject(
                "stale-reviewed-design",
                "Review the changed design or reuse evidence before previewing init.",
                3,
            )
        for row in design["selection"]["repositories"]:
            texts = list(row["defer"].values())
            texts.extend(
                v for book in row.get("runbooks", {}).values() for v in book.values()
            )
            if any(
                isinstance(v, str)
                and re.search(r"""(?:^|[\s"'(<=>`])(?:/|[A-Za-z]:[\\/]|\\\\)""", v)
                for v in texts
            ):
                reject(
                    "private-design-text",
                    "Use shareable revisit conditions and runbook instructions "
                    "without absolute paths.",
                )
        assets = verify_assets()
        workspace_id = design["core"]["workspaceId"]
        identities = [dict(owner=workspace_id, name=name) for name in mapped]
        if not identities:
            reject(
                "invalid-rendered-ofs",
                "The preview failed pinned OFS configuration validation.",
                4,
            )
        factory = dict(
            schemaVersion="0.1",
            name=workspace_id,
            codeForges=["github"],
            repositories=[dict(repo, deferred=True) for repo in identities],
            workerDefaults=dict(model="unconfigured"),
            blueprint=dict(
                worker="foreman",
                start=dict(to="inspect"),
                stages=dict(
                    inspect=dict(
                        worker="foreman",
                        prompt="Review the offline handoff in FACTORY.md.",
                        to="end",
                    )
                ),
            ),
        )
        worker = dict(workerRole="foreman", requiredRepos=identities)
        validate_ofs(factory, worker, mapped)
        validate_delivery(design)
        saved = dict(command_result("design plan", "plan", []), design=design)
        assessed = {
            r["scope"]["pathBinding"]: r["findings"]
            for r in assessment[0]["assessment"]["repositories"]
        }
        findings = {
            key: assessed[path_binding(root.path / row["path"])]
            for key, row in mapped.items()
        }
        core = {
            "design.json": encode(saved).decode(),
            "workspace.json": encode(
                dict(
                    version=1,
                    workspaceId=workspace_id,
                    profile="local-existing-workspace",
                    pathBase="command-center-grandparent"
                    if destination == DEFAULT_CENTER
                    else "command-center-parent",
                    repositories=list(mapped.values()),
                )
            ).decode(),
            "factory.yaml": encode(factory).decode(),
            "workers/foreman/worker.md": "---\n"
            + encode(worker).decode()
            + "---\n\n"
            + """# Foreman

Review the resolved repository scope and the cited setup and check evidence.
Report missing inputs and hand off findings to the owner. This role has no
write, execution, dispatch or approval authority.
""",
            "FACTORY.md": assets["assets/templates/factory-guide.md"].decode(),
            "knowledge/README.md": knowledge(findings),
            "ownership.json": encode(
                dict(version=1, workspaceId=workspace_id, files="create-only")
            ).decode(),
            "governance/gates.json": encode(design["deliveryGates"]).decode(),
        }
        sample_inputs = {}
        if values.get("behavior-sample"):
            prefix = "assets/templates/behavior-sample/"
            for path, content in assets.items():
                if path.startswith(prefix):
                    relative_path = path.removeprefix(prefix)
                    if relative_path == "reviewed/observer.txt":
                        relative_path = "reviewed/observer.py"
                    core[f"behavior-sample/{relative_path}"] = content.decode()
            sample_inputs = {"behaviorSample": MANIFEST_SHA256}
        files = sorted(
            [file_record(p, c) for p, c in core.items()] + design["fileDiff"],
            key=lambda f: f["path"],
        )
        git = dict(
            directories=[".git/objects", ".git/refs"],
            files=[
                file_record(".git/HEAD", "ref: refs/heads/main\n"),
                file_record(
                    ".git/config",
                    "[core]\n\trepositoryformatversion = 0\n\tbare = false\n",
                ),
            ],
        )
        plan = dict(
            version=1,
            workspaceId=workspace_id,
            destination=destination,
            execution="disabled",
            workspace=binding,
            git=git,
            inputs=dict(
                design["inputs"],
                reviewedDesign=reviewed_hash,
                catalog=design["catalog"],
                foundationLock=FOUNDATION_LOCK,
                **sample_inputs,
                sources={r["id"]: r["references"] for r in design["repositories"]},
            ),
            files=files,
            writeSet=write_manifest(files + git["files"], git["directories"]),
        )
        root.check()
        if not publication and occupied():
            reject(
                "init-destination-occupied",
                f'The destination "{destination}" is occupied.',
            )
        return dict(plan, sha256=digest(encode(plan)))


def plan_init(values, *, publication=False):
    diagnostics = []
    try:
        return diagnostics, render(values, diagnostics, publication=publication)
    except ScopeError as error:
        diagnostics.append(error.diagnostic)
    except AssetError:
        diagnostics.append(
            ScopeError(
                "invalid-validator-pin",
                "The local validation inputs do not match the supported pins.",
            ).diagnostic
        )
    except OSError:
        diagnostics.append(
            ScopeError(
                "init-input-unavailable", "A local init input is unavailable.", 3
            ).diagnostic
        )
    except (KeyError, TypeError, ValueError, RecursionError):
        diagnostics.append(
            ScopeError(
                "invalid-init-input", "Review the init input documents."
            ).diagnostic
        )
    return diagnostics, None
