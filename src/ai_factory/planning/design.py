"""Read-only, scope-bound Command Center planning."""

import json
import re
import stat
import unicodedata
from pathlib import Path

from ..resources.asset_store import AssetError
from ..utils.scope import (
    Boundaries,
    ScopeError,
    digest,
    identity,
    path_binding,
    pruned,
    relative,
    roots,
)
from ..utils.serialization import encode, parse_json
from .assessment import Inspection
from .design_catalog import CATALOG, GROUPS, PRESETS, SKILL, catalog

ACTIONS = ("include", "reuse", "exclude", "defer")
VERIFICATION = GROUPS["verification"]


def reject(code, message, exit_code=2):
    raise ScopeError(code, message, exit_code)


def logical(value):
    return isinstance(value, str) and re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", value)


def document_bytes(label, path):
    path = Path(path).absolute()
    try:
        with Boundaries() as stack:
            parent = stack.open_workspace(path.parent)
            info = parent.entry(path.name)
            if info is None:
                raise FileNotFoundError(path)
            if not stat.S_ISREG(info.st_mode):
                reject(
                    "invalid-input",
                    f"Use a regular local file for the {label} document.",
                )
            if info.st_size > 1024 * 1024:
                reject("input-limit", f"The {label} document exceeds the input limit.")
            raw, _ = parent.read(path.name, 1024 * 1024)
    except OSError:
        reject("missing-design-input", f"Provide the local {label} document.", 3)
    try:
        value = parse_json(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError) as error:
        if str(error) == "An input JSON object repeats a key.":
            reject("duplicate-key", str(error))
        reject("invalid-json", f"Use valid JSON in the {label} document.")
    if not isinstance(value, dict):
        reject("invalid-input", f"The {label} document must be an object.")
    return value, raw


def document(label, path):
    value, raw = document_bytes(label, path)
    return value, digest(raw)


def version(value, label, key="version"):
    if (
        not isinstance(value, dict)
        or type(value.get(key)) is not int
        or value[key] != 1
    ):
        reject("unsupported-version", f"Use version 1 of the {label} document.")


def indexed(document, label):
    rows = document.get("repositories")
    if not isinstance(rows, list) or len(rows) > 32:
        reject("invalid-repositories", f"Provide up to 32 {label} repository rows.")
    result = {}
    for row in rows:
        if not isinstance(row, dict) or not logical(row.get("id")):
            reject(
                "invalid-repository-id",
                f"Use valid logical IDs in the {label} document.",
            )
        key = row["id"]
        if key in result:
            reject("duplicate-repository", f"Repository {key} is repeated in {label}.")
        result[key] = row
    return dict(sorted(result.items()))


def normalize(row, options):
    repo = row["id"]
    if row.keys() - {"id", "preset", "settings", "runbooks", *ACTIONS}:
        reject(
            "unknown-selection-field", f"Review unknown selection fields for {repo}."
        )
    preset = row.get("preset", "custom")
    if not isinstance(preset, str) or preset not in PRESETS:
        reject("unknown-preset", f"Choose a supported preset for {repo}.")
    settings = row.get("settings", {})
    if (
        not isinstance(settings, dict)
        or settings.keys() - {"agent", "detail"}
        or not all(logical(v) for v in settings.values())
        or settings.get("detail", "brief") not in ("brief", "detailed")
    ):
        reject("invalid-settings", f"Check host and detail settings for {repo}.")
    choices = {}
    for action in ACTIONS:
        object_mode = action in ("reuse", "defer")
        entries = row.get(action, {} if object_mode else [])
        if not isinstance(entries, dict if object_mode else list):
            reject("invalid-choice", f"Check the {action} choices for {repo}.")
        for key in entries:
            if not isinstance(key, str) or key not in options:
                reject(
                    "unknown-option", f"Check option IDs in {repo} against the catalog."
                )
            if key in choices:
                reject(
                    "contradictory-choice",
                    f"Choose a single disposition for {repo}/{key}.",
                )
            value = entries[key] if object_mode else None
            if object_mode and (
                not isinstance(value, str) or not value.strip() or len(value) > 512
            ):
                reject(
                    "invalid-choice",
                    f"Supply a source or revisit condition for {repo}/{key}.",
                )
            choices[key] = (action, value)
    runbooks = row.get("runbooks", {})
    if not isinstance(runbooks, dict):
        reject("invalid-runbooks", "Supply runbooks keyed by verification option.")
    fields = {"command", "prerequisites", "expected", "cleanup"}
    for key, book in runbooks.items():
        if (
            key not in VERIFICATION
            or not isinstance(book, dict)
            or book.keys() != fields | {"timeoutSeconds"}
            or any(
                not isinstance(book[f], str)
                or not book[f].strip()
                or re.search(r"[\r\n\x00]", book[f])
                for f in fields
            )
            or type(book["timeoutSeconds"]) is not int
            or not 0 < book["timeoutSeconds"] < 2**53
        ):
            reject(
                "invalid-runbook",
                f"Provide a command, positive timeout "
                f"and review details for {repo}/{key}.",
            )
    return preset, settings, choices, runbooks


def anchors(data):
    result = set()
    fence = None
    for line in data.decode("utf-8", errors="replace").splitlines():
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
        if fence:
            if (
                marker
                and marker[1][0] == fence[0]
                and len(marker[1]) >= len(fence)
                and not marker[2].strip()
            ):
                fence = None
            continue
        if marker and (marker[1][0] == "~" or "`" not in marker[2]):
            fence = marker[1]
            continue
        heading = re.match(r"^ {0,3}#{1,6}[ \t]+(.+?)\s*#*\s*$", line)
        if heading:
            base = unicodedata.normalize("NFC", heading[1].strip().lower())
            base = "".join(
                c
                for c in base
                if unicodedata.category(c)[0] in "LN" or c in "_-" or c.isspace()
            )
            base = re.sub(r"\s", "-", base)
            candidate = base
            count = 0
            while candidate in result:
                count += 1
                candidate = f"{base}-{count}"
            result.add(candidate)
    return result


def reference(root, exclusions, source, repo, key):
    path, sep, section = source.partition("#")
    if (
        not path
        or ":" in path
        or re.search(r"[\x00-\x1f]", source)
        or (sep and not section)
    ):
        reject("unsafe-reuse", f"Use a repository-relative source for {repo}/{key}.")
    parts = relative(path)
    if not parts or pruned(parts, exclusions):
        reject(
            "unsafe-reuse",
            f"The source for {repo}/{key} is outside approved evidence scope.",
        )
    if any(
        (p.startswith(".") and p != ".github")
        or re.search(r"\.(pem|key|p12)$", p, re.I)
        for p in parts
    ):
        reject("unsafe-reuse", f"Choose a shareable source for {repo}/{key}.")
    try:
        with Boundaries() as stack:
            parent = root
            for part in parts[:-1]:
                parent = stack.directory(parent, part)
                if parent.entry(".git") is not None:
                    raise FileNotFoundError(path)
            data, _ = parent.read(parts[-1], 128 * 1024, single_link=True)
    except (OSError, ScopeError):
        reject(
            "reuse-unavailable", f"Choose a readable scoped source for {repo}/{key}.", 3
        )
    if sep and section not in anchors(data):
        reject(
            "reuse-section-missing",
            f"Choose an existing Markdown section for {repo}/{key}.",
            3,
        )
    ref = dict(repository=repo, path=path, sha256=digest(data))
    if sep:
        ref["section"] = section
    return ref


def recommendations(findings, preset, choices, options):
    guides = [f for f in findings if f.get("code") == "instructions"]
    signals = {
        key: next((f for f in findings if f.get("code") == code), None)
        for key, code in (
            ("api", "api-assertion"),
            ("browser", "browser-assertion"),
            ("unit", "test-script-declared"),
        )
    }
    if signals["api"] or signals["browser"]:
        recommended = "feature-delivery"
    elif any(f.get("code") == "ci-definition" for f in findings):
        recommended = "review"
    elif signals["unit"] or any(
        f.get("sourcePath") in ("FACTORY.md", "README.md", "AGENTS.md") for f in guides
    ):
        recommended = "lean"
    else:
        recommended = "custom"
    check = next((key for key, signal in signals.items() if signal), None)

    def starting(name):
        return PRESETS[name] + ([check] if name == "feature-delivery" and check else [])

    result = []
    for key in starting(recommended):
        paths = (
            ["FACTORY.md", "AGENTS.md", "README.md"]
            if key == "agent-guide"
            else ["FACTORY.md", "README.md"]
        )
        source = (
            next(
                (f for path in paths for f in guides if f.get("sourcePath") == path),
                None,
            )
            if key in ("quickstart", "agent-guide")
            else signals.get(key)
        )
        reuse = source and key in ("quickstart", "agent-guide", "api", "browser")
        item = dict(
            options[key],
            action="reuse" if reuse else "include",
            ownerChoice=key in choices,
        )
        if reuse:
            item["files"] = []
        if source and isinstance(source.get("sourcePath"), str):
            item["evidence"] = {
                k: source[k]
                for k in ("sourcePath", "confidence", "line")
                if k in source
            }
        result.append(item)
    return recommended, result, sorted(starting(preset))


def preview(row, old, findings, root, exclusions, options, prior, diagnostics):
    repo = row["id"]
    preset, settings, choices, books = normalize(row, options)
    old_preset, old_settings, old_choices, old_books = normalize(old, options)
    preset = preset if "preset" in row else old_preset
    settings = old_settings | settings
    choices = old_choices | choices
    books = old_books | books
    recommended, suggestions, starting = recommendations(
        findings, preset, choices, options
    )
    resolved, refs, lost, planned = [], [], [], {}
    policy = dict(
        id=repo,
        preset=preset,
        settings=settings,
        include=[],
        reuse={},
        exclude=[],
        defer={},
    )
    if books:
        policy["runbooks"] = books
    for key, (action, value) in sorted(choices.items()):
        option = options[key]
        active = action in ("include", "reuse")
        if active and key in ("remote", "search"):
            reject(
                "policy-conflict",
                f"{repo}/{key} must stay excluded or deferred in Foundation.",
            )
        item = dict(id=key, action=action, files=[], requires=option["requires"])
        if action == "reuse":
            try:
                ref = reference(root, exclusions, value, repo, key)
                if (
                    key in prior
                    and old_choices.get(key) == (action, value)
                    and prior[key] != ref
                ):
                    reject(
                        "stale-reuse",
                        f"The source for {repo}/{key} changed. "
                        "Review it and submit a fresh selection.",
                        3,
                    )
            except ScopeError as error:
                diagnostics.append(dict(error.diagnostic, repository=repo, option=key))
                continue
            refs.append(dict(option=key, **ref))
            item["reference"] = ref
        if action == "defer":
            item["revisitWhen"] = value
        missing = [
            needed
            for needed in option["requires"]
            if choices.get(needed, ("",))[0] not in ("include", "reuse")
        ]
        if active:
            item["unmetPrerequisites"] = [
                f"Select or reuse {needed}." for needed in missing
            ] + [option["prerequisites"]]
            if missing:
                item["blocked"] = True
                lost.append(
                    f"{key} requires {', '.join(missing)}. "
                    "Reuse the prerequisite, defer this choice or reduce scope."
                )
        runnable = key in books or (
            key == "unit"
            and all(
                any(
                    f.get("code") == code and f.get("sourcePath") == path
                    for f in findings
                )
                for code, path in (
                    ("test-script-declared", "package.json"),
                    ("dependency-lock", "package-lock.json"),
                )
            )
        )
        if action == "include" and key in VERIFICATION and not runnable:
            lost.append(
                f"{key} has no runnable procedure. Configure runbooks.{key} "
                "with a command, timeout and review details."
            )
        if (
            action == "include"
            and not missing
            and (key not in VERIFICATION or runnable)
        ):
            for file in option["files"]:
                target = f"repositories/{repo}/{file}"
                planned.setdefault(target, []).append(key)
                item["files"].append(target)
        if not active and key in VERIFICATION:
            lost.append(
                f"{key} coverage is omitted. Work requiring that method is ineligible. "
                "Required verification gates still apply."
            )
        resolved.append(item)
        if action in ("reuse", "defer"):
            policy[action][key] = value
        else:
            policy[action].append(key)
    available = [
        item["id"]
        for item in resolved
        if item["action"] in ("include", "reuse") and not item.get("blocked")
    ]
    result = dict(
        id=repo,
        preset=preset,
        settings=settings,
        recommendedPreset=recommended,
        recommended=suggestions,
        choices=resolved,
        references=refs,
        coverageLost=lost,
        verification="unqualified",
        browserReadiness="unqualified",
        presetComparison=dict(
            starting=starting,
            added=[k for k in available if k not in starting],
            omitted=[k for k in starting if k not in available],
        ),
    )
    if books:
        result["runbooks"] = books
    return result, policy, planned


def render(repo, planned, options, assets):
    checks = []
    for choice in repo["choices"]:
        key = choice["id"]
        if (
            key not in VERIFICATION
            or choice["action"] not in ("include", "reuse")
            or choice.get("blocked")
        ):
            continue
        check = dict(
            id=f"{repo['id']}/{key}",
            repository=repo["id"],
            approval="owner-required",
            status="blocked",
        )
        if choice["action"] == "reuse":
            check["reference"] = choice["reference"]
        elif choice["files"]:
            check.update(status="draft", runbook=choice["files"][0])
        checks.append(check)
    files = []
    for path, keys in planned.items():
        lines = []
        for key in keys:
            option = options[key]
            if key == "tasks":
                content = encode(
                    dict(
                        version=1,
                        tasks=[
                            dict(
                                id=f"{repo['id']}/first-change",
                                status="draft",
                                requirement=(
                                    "Demonstrate an owner-approved "
                                    "behavior on a scoped change."
                                ),
                                scope=[repo["id"]],
                                dependsOn=[],
                                acceptanceCriteria=[
                                    dict(
                                        id="behavior",
                                        expected=(
                                            "The approved assertion fails on the "
                                            "broken candidate and passes after "
                                            "the fix. Record the relevant suite "
                                            "outcome."
                                        ),
                                    )
                                ],
                                checkIds=[c["id"] for c in checks],
                            )
                        ],
                    )
                ).decode()
                break
            lines.extend(
                [
                    f"## {key}",
                    "",
                    option["why"] + ".",
                    f"Prerequisites: {option['prerequisites']}.",
                ]
            )
            if repo["settings"].get("detail") == "detailed":
                lines.append(f"Maintenance: {option['maintenance']}.")
            details = ""
            if key in ("criteria", "handoff", "provenance"):
                details = assets[f"assets/templates/{key}.md"].decode()
            elif key in VERIFICATION:
                check_id = f"{repo['id']}/{key}"
                book = repo.get("runbooks", {}).get(key)
                if book:
                    details = "\n".join(
                        [
                            f"Check ID: {check_id}",
                            f"Working directory: logical checkout {repo['id']} "
                            "in a disposable copy",
                            "Invocation: "
                            + json.dumps(book["command"], ensure_ascii=False),
                            "Prerequisites: Owner approval of the command and "
                            + book["prerequisites"],
                            f"Timeout: {book['timeoutSeconds']} seconds",
                            "Expected observations: " + book["expected"],
                            "Cleanup: " + book["cleanup"],
                        ]
                    )
                else:
                    details = (
                        assets["assets/templates/verification-draft.md"]
                        .decode()
                        .replace("{check_id}", check_id)
                        .replace("{repo}", repo["id"])
                    )
            if details:
                lines.extend(["", details, ""])
            if key == "browser":
                lines.append("Browser readiness: unqualified.")
            lines.extend(["Status: planning only. Execution is disabled.", ""])
        else:
            content = "\n".join(lines)
        files.append(
            dict(action="create", path=path, content=content, sha256=digest(content))
        )
    return checks, files


def delta(previous, repositories, files):
    def index(rows, kind):
        if kind == "choices":
            return {
                f"{r['id']}/{c['id']}": (
                    dict(repository=r["id"], option=c["id"]),
                    {k: v for k, v in c.items() if k != "requires"},
                )
                for r in rows
                for c in r["choices"]
            }
        if kind == "settings":
            return {
                r["id"]: (
                    dict(repository=r["id"]),
                    dict(preset=r.get("preset"), settings=r.get("settings")),
                )
                for r in rows
            }
        return {f["path"]: (dict(path=f["path"]), f) for f in rows}

    result = {}
    for kind in ("choices", "settings", "files"):
        before = index(
            previous["fileDiff"] if kind == "files" else previous["repositories"], kind
        )
        after = index(files if kind == "files" else repositories, kind)
        changes = []
        for key in sorted(before.keys() | after.keys()):
            old = before.get(key, (None, None))[1]
            new = after.get(key, (None, None))[1]
            if old != new:
                changes.append(
                    dict((after.get(key) or before[key])[0], before=old, after=new)
                )
        result[kind] = changes
    return result


def resolve(values, diagnostics, *, reviewed=None, inputs=None, recheck=False):
    if inputs is None:
        inputs = (
            document("assessment", values["assessment"]),
            document("mapping", values["mapping"]),
        )
    (assessment, assessment_hash), (mapping, mapping_hash) = inputs
    selection = (
        reviewed["selection"]
        if reviewed is not None
        else document("selection", values["selection"])[0]
    )
    version(assessment, "assessment", "schemaVersion")
    version(mapping, "mapping")
    version(selection, "selection")
    if mapping.keys() - {"version", "workspaceId", "repositories"}:
        reject(
            "invalid-mapping",
            "Use only version, workspaceId and repositories in the mapping.",
        )
    if selection.keys() - {"version", "repositories"}:
        reject(
            "unknown-selection-field",
            "Review the top-level selection fields against the catalog.",
        )
    if assessment.get("command") != "assess" or assessment.get("exitCode") not in (
        0,
        1,
    ):
        reject(
            "assessment-incomplete",
            "Complete a scoped assessment before resolving a design.",
            3,
        )
    if not isinstance(assessment.get("assessment"), dict):
        reject("invalid-assessment", "Provide the scoped assessment CLI envelope.")
    assessed = indexed(assessment["assessment"], "assessment")
    mapped = indexed(mapping, "mapping")
    selected = indexed(selection, "selection")
    if selected.keys() != mapped.keys():
        reject(
            "selection-scope-mismatch",
            "Supply exactly one selection row per mapped logical repository.",
        )
    workspace_id = mapping.get("workspaceId")
    if not logical(workspace_id):
        reject("invalid-workspace-id", "Provide a logical workspaceId in the mapping.")
    previous, saved_hash, old_rows, prior = None, None, {}, {}
    if values.get("saved"):
        saved, saved_hash = document("saved design", values["saved"])
        version(saved, "saved design envelope", "schemaVersion")
        previous = saved.get("design")
        if (
            saved.get("command") != "design plan"
            or saved.get("exitCode") != 0
            or not isinstance(previous, dict)
        ):
            reject(
                "invalid-saved-design",
                "Provide a completed design plan as the saved design.",
            )
        version(previous, "saved design")
        version(previous.get("catalog"), "saved catalog")
        if previous["core"]["workspaceId"] != workspace_id:
            reject(
                "saved-workspace-conflict",
                "Use a saved design for this logical workspace.",
            )
        old_rows = indexed(previous["selection"], "saved selection")
        prior = {
            key: {
                ref["option"]: {k: v for k, v in ref.items() if k != "option"}
                for ref in row["references"]
            }
            for key, row in indexed(previous, "saved design").items()
        }
    workspace = values.get("workspace", ".")
    bindings = {}
    for repo in assessed.values():
        scope = repo.get("scope")
        if not isinstance(scope, dict) or not isinstance(scope.get("pathBinding"), str):
            reject(
                "assessment-scope-missing",
                "Refresh the assessment to bind its repository scope.",
                3,
            )
        if scope["pathBinding"] in bindings:
            reject(
                "duplicate-repository", "The assessment repeats a repository binding."
            )
        bindings[scope["pathBinding"]] = repo
    entries = []
    locations = set()
    for key, row in mapped.items():
        if row.keys() - {"id", "path"} or not isinstance(row.get("path"), str):
            reject("invalid-mapping", f"Supply a relative checkout path for {key}.")
        relative(row["path"])
        location = path_binding(Path(workspace) / row["path"])
        if location not in bindings:
            reject(
                "out-of-scope-root", f"The mapping for {key} is outside assessed scope."
            )
        if location in locations:
            reject(
                "duplicate-repository",
                "The mapping assigns more than one ID to a checkout.",
            )
        locations.add(location)
        entries.append((key, row["path"], bindings[location]))
    if locations != bindings.keys():
        reject("mapping-scope-mismatch", "Map each assessed checkout exactly once.")
    groups, options, catalog_hash, assets = catalog()
    for row in [*selected.values(), *old_rows.values()]:
        normalize(row, options)
    repositories, policies, files, checks, coverage, unchanged = [], [], [], [], [], []
    scope_hashes = {}
    with Boundaries() as stack:
        opened = roots(stack, workspace, [path for _, path, _ in entries])
        for (key, _, assessed_row), opened_repo in zip(entries, opened, strict=True):
            root = opened_repo.root
            scope = assessed_row["scope"]
            if opened_repo.binding != scope["pathBinding"] or list(
                identity(root.stat)
            ) != scope.get("directory"):
                reject(
                    "assessment-scope-changed",
                    "Reassess the changed repository scope.",
                    3,
                )
            paths = scope.get("exclusions")
            if not isinstance(paths, list) or not all(
                isinstance(p, str) for p in paths
            ):
                reject(
                    "invalid-assessment",
                    "Assessment exclusions must be relative paths.",
                )
            exclusions = [relative(p) for p in paths]
            scope_hashes[key] = digest(encode(scope))
            if (
                key in old_rows
                and previous["inputs"]["scope"].get(key) != scope_hashes[key]
            ):
                reject(
                    "saved-scope-conflict",
                    f"Review saved choices for {key} against the changed scope.",
                )
            findings = assessed_row.get("findings")
            if not isinstance(findings, list) or not all(
                isinstance(f, dict) for f in findings
            ):
                reject(
                    "invalid-assessment",
                    "Provide the assessment findings for each scoped repository.",
                )
            if reviewed is not None or recheck:
                with Boundaries() as inspection:
                    current = Inspection(inspection, root, exclusions).inspect()
                if current != findings:
                    diagnostics.append(
                        ScopeError(
                            "assessment-evidence-changed",
                            f"Reassess the changed evidence for {key}.",
                            3,
                        ).diagnostic
                    )
            try:
                repo, policy, planned = preview(
                    selected[key],
                    old_rows.get(key, {"id": key}),
                    findings,
                    root,
                    exclusions,
                    options,
                    prior.get(key, {}),
                    diagnostics,
                )
            except ScopeError as error:
                diagnostics.append(error.diagnostic)
                continue
            repositories.append(repo)
            policies.append(policy)
            repo_checks, repo_files = render(repo, planned, options, assets)
            checks.extend(repo_checks)
            files.extend(repo_files)
            if any(c["id"] == "tasks" and c["files"] for c in repo["choices"]):
                coverage.append(
                    dict(
                        repository=key,
                        criterion="behavior",
                        taskId=f"{key}/first-change",
                        checkIds=[c["id"] for c in repo_checks],
                        status="unqualified" if repo_checks else "missing",
                    )
                )
            unchanged.extend(
                ref
                for ref in repo["references"]
                if prior.get(key, {}).get(ref["option"])
                == {k: v for k, v in ref.items() if k != "option"}
            )
    if diagnostics:
        return {}
    disagreements = []
    for key in sorted(options):
        if "FACTORY.md" in options[key]["files"]:
            actions = {
                r["id"]: c["action"]
                for r in repositories
                for c in r["choices"]
                if c["id"] == key
            }
            if len(set(actions.values())) > 1:
                disagreements.append(
                    dict(
                        path="FACTORY.md",
                        option=key,
                        choices=actions,
                        resolution="repository-local",
                    )
                )
    files.sort(key=lambda f: f["path"])
    design = dict(
        version=1,
        catalog=dict(version=1, sha256=catalog_hash, path=CATALOG),
        inputs=dict(
            assessment=assessment_hash,
            mapping=mapping_hash,
            selection=digest(encode(policies)),
            scope=scope_hashes,
            saved=saved_hash,
        ),
        core=dict(
            workspaceId=workspace_id,
            repositoryIds=list(mapped),
            execution="disabled",
            ofsSchemaVersion="0.1",
            requiredFiles=[
                "design.json",
                "workspace.json",
                "ownership.json",
                "factory.yaml",
                "governance/gates.json",
            ],
            requiredStructure=["OFS blueprint", "Worker and stage references"],
        ),
        deliveryGates=dict(
            version=1,
            execution="disabled",
            approval="owner-required",
            checks=checks,
            requiredCoverage=coverage,
        ),
        planningOnly=True,
        writeAccess="none",
        toolQualification="unqualified",
        phase2Gates="protected",
        phase3Dispatch="disabled",
        repositories=repositories,
        selection=dict(version=1, repositories=policies),
        unchangedReferences=unchanged,
        sharedFileDisagreements=disagreements,
        fileDiff=files,
    )
    if previous:
        design["proposalDelta"] = delta(previous, repositories, files)
    result = dict(
        design=design,
        selectionMethods=dict(investigationSkill=SKILL, manualCatalog=CATALOG),
    )
    if values.get("catalog"):
        result["catalogGroups"] = groups
    return result


def plan_design(values):
    diagnostics = []
    try:
        return diagnostics, resolve(values, diagnostics)
    except ScopeError as error:
        diagnostics.append(error.diagnostic)
    except OSError:
        diagnostics.append(
            ScopeError(
                "design-input-unavailable",
                "A local design input or filesystem boundary is unavailable.",
                3,
            ).diagnostic
        )
    except (KeyError, TypeError, ValueError, RecursionError, AssetError):
        diagnostics.append(
            ScopeError(
                "invalid-design-input", "Review the design input schema."
            ).diagnostic
        )
    return diagnostics, {}
