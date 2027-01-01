"""Read-only, pinned equip selection for an existing Command Center."""

import re
import stat
from pathlib import PurePosixPath

from ..planning.design import indexed, logical, reject, version
from ..resources.asset_store import AssetError, verify_assets
from ..utils.diagnostics import diagnostic
from ..utils.scope import Boundaries, ScopeError, digest, identity, path_binding
from ..utils.serialization import encode, parse_json

CATALOG = "assets/skills/catalog.json"
LICENSE = "assets/licenses/lstack-skill.txt"
NOTICE = "assets/references/lstack-third-party-notices.md"
TIERS = {"factory", "worker", "host-global"}


def document(raw):
    try:
        value = parse_json(raw.decode("utf-8"))
    except (ValueError, RecursionError):
        reject("invalid-equip-input", "Equip inputs must contain valid JSON.")
    if not isinstance(value, dict):
        reject("invalid-equip-input", "Equip inputs must be JSON objects.")
    return value


def local_document(root, name):
    info = root.entry(name)
    if info is None:
        return None
    if not stat.S_ISREG(info.st_mode):
        reject("unsafe-equip-input", f"{name} must be a regular local file.")
    if info.st_size > 128 * 1024:
        reject("equip-input-limit", f"{name} exceeds the equip input limit.")
    return document(root.read(name, 128 * 1024)[0])


def require_committed_center(stack, root):
    parent = root.parent
    if parent is None:
        return
    destination = root.path.name
    ledger_root = parent
    if destination == "factory" and parent.path.name == ".evidence-scout":
        destination = ".evidence-scout/factory"
        ledger_root = parent.parent

    pointer = ".factory-publication-" + digest(destination)
    if parent.entry(pointer) is None:
        return
    try:
        claim = local_document(parent, pointer)
        name = claim["journal"]
        if not re.fullmatch(r"\.factory-init-[a-f0-9]{64}", name):
            raise ValueError()
        if destination == ".evidence-scout/factory" and ledger_root.entry(name) is None:
            ledger_root = root
        ledger = stack.directory(ledger_root, name)
        expected = [str(n) for n in identity(ledger.stat)]
        intent = local_document(ledger, "intent.json")
        receipt = local_document(ledger, "receipt-" + digest("."))
        if (
            claim["identity"] == expected
            and intent["destination"] == destination
            and local_document(ledger, "complete.json") == intent
            and receipt["identity"] == [str(n) for n in identity(root.stat)]
            and stat.S_IMODE(ledger.stat.st_mode) == 0o700
        ):
            return
    except (ValueError, OSError, KeyError, TypeError):
        pass
    reject(
        "init-publication-pending",
        "Recover the Command Center before using its contents.",
        5,
    )


def id_list(value):
    return (
        isinstance(value, list)
        and all(logical(item) for item in value)
        and len(set(value)) == len(value)
    )


def pinned_profile(assets, profile_id):
    path = f"assets/profiles/{profile_id}.json"
    if not logical(profile_id) or path not in assets:
        reject(
            "unsupported-equip-profile",
            "Select a profile pinned in the Factory distribution.",
        )
    profile = document(assets[path])
    version(profile, "equip profile", "schemaVersion")
    agents = profile.get("agents")
    if profile.get("id") != profile_id or not id_list(agents) or not agents:
        reject(
            "invalid-equip-profile",
            "The pinned equip profile must name unique agent IDs.",
        )
    paths = [f"assets/agents/{agent}/agent.json" for agent in agents]
    roles = [document(assets[name]) for name in paths]
    for agent, role in zip(agents, roles, strict=True):
        if (
            role.get("id") != agent
            or not isinstance(role.get("role"), str)
            or not isinstance(role.get("candidateWrites"), list)
            or not isinstance(role.get("stages"), dict)
            or not role["stages"]
            or not all(logical(skill) for skill in role["stages"].values())
        ):
            reject(
                "invalid-equip-profile",
                "Each equip agent must declare a role and valid stage skill IDs.",
            )
    if (
        not isinstance(profile.get("tools"), dict)
        or not id_list(profile.get("gates"))
        or any(
            not isinstance(row, dict)
            or row.get("requirement") not in ("required", "optional")
            for row in profile["tools"].values()
        )
    ):
        reject(
            "invalid-equip-profile",
            "The pinned equip profile must declare tools and gates.",
        )
    return (
        profile,
        roles,
        digest(encode([digest(assets[name]) for name in [path, *paths]])),
    )


def valid_notices(row, assets):
    provenance = row["provenance"]
    if provenance["source"] == "subsy/ralph-tui":
        notice = "assets/licenses/ralph-tui.txt"
        return row["notices"] == [notice] and notice in assets
    if provenance["source"] == "Colibri LStack":
        return {LICENSE, NOTICE}.issubset(row["notices"]) and all(
            path in assets for path in row["notices"]
        )
    return provenance["origin"] == "local" and row["notices"] == []


def catalog(assets):
    """Parse metadata from authenticated assets and check the dependency graph."""
    data = document(assets[CATALOG])
    version(data, "skill catalog")
    rows = data.get("skills")
    if not isinstance(rows, list) or not rows:
        reject("invalid-equip-catalog", "Expected a nonempty skill catalog.")
    result = {}
    for row in rows:
        name = row["name"]
        bundle = f"assets/skills/{row['pack']}/{name}"
        if (
            not logical(name)
            or name in result
            or row["path"] != f"{bundle}/SKILL.md"
            or row["path"] not in assets
            or not all(
                id_list(row[key])
                for key in ("dependencies", "required", "optional", "writes")
            )
            or not all(
                path in assets or path == "packages/core/dist/skill-tools.js"
                for path in row["resources"]
            )
            or not valid_notices(row, assets)
        ):
            reject("invalid-equip-catalog", f"Invalid catalog entry for {name}.")
        result[name] = row
    for name in result:
        closure(result, [name])
    return result


def closure(rows, seeds):
    members = set()

    def visit(name, chain):
        if name in chain:
            reject("invalid-equip-catalog", "Skill dependency cycle.")
        if name in members:
            return
        members.add(name)
        if name in rows:
            for dependency in rows[name]["dependencies"]:
                if dependency not in rows:
                    reject("invalid-equip-catalog", f"Missing dependency {dependency}.")
                visit(dependency, (*chain, name))

    for seed in seeds:
        visit(seed, ())
    return sorted(members)


def selected_skill(row, pins, rights):
    name = row["name"]
    bundle = row["path"].removesuffix("/SKILL.md")
    notices = {
        f"{bundle}/LICENSE.txt" if path == LICENSE else path: pins[path]
        for path in row["notices"]
    }
    files = {
        path: pins[path]
        for path in set(pins) | set(row["resources"])
        if (path.startswith(bundle + "/") or path in row["resources"])
        and path.startswith("assets/")
        and path not in notices
    }
    return dict(
        id=name,
        pack=row["pack"],
        mode=row["mode"],
        requires=row["dependencies"],
        capabilities={key: row[key] for key in ("required", "optional", "writes")},
        provenance=row["provenance"],
        rights=rights.get(
            name,
            "cleared" if row["provenance"]["review"] == "approved" else "unresolved",
        ),
        files=files,
        notices=notices,
        runtimeResources=[
            path for path in row["resources"] if not path.startswith("assets/")
        ],
    )


def collisions(stack, root, names, packs, inventory, issue, *, publication=False):
    occupied = inventory.get("occupied", {})
    if not isinstance(occupied, dict) or any(
        tier not in TIERS or not id_list(ids) for tier, ids in occupied.items()
    ):
        reject(
            "invalid-equip-metadata",
            "Occupied skill names must be grouped by factory, worker "
            "or host-global tier.",
        )
    conflicts = {
        (tier, name) for tier, ids in occupied.items() for name in ids if name in names
    }

    def directory(parent, name):
        info = parent.entry(name) if parent else None
        return (
            stack.directory(parent, name)
            if info and stat.S_ISDIR(info.st_mode)
            else None
        )

    if not publication and root.entry("skills") is not None:
        skills = directory(root, "skills")
        bundles = directory(directory(skills, "assets"), "skills")
        pack_dirs = {pack: directory(bundles, pack) for pack in set(packs.values())}
        for name in names:
            pack = pack_dirs.get(packs.get(name))
            if not skills or skills.entry(name) or (pack and pack.entry(name)):
                conflicts.add(("factory", name))
        if not any(tier == "factory" for tier, _ in conflicts):
            issue(
                2,
                "equip-destination-occupied",
                "Fixture equip requires a vacant skills directory.",
            )
    for tier, name in sorted(conflicts):
        issue(2, "skill-collision", f"{tier} skill name {name} is occupied.")
    return [dict(tier=tier, skill=name) for tier, name in sorted(conflicts)]


def tools_for(profile, inventory, issue):
    observed = inventory.get("tools", {})
    if (
        not isinstance(observed, dict)
        or len(observed) > 64
        or any(
            not logical(name) or not isinstance(row, dict)
            for name, row in observed.items()
        )
    ):
        reject("invalid-equip-metadata", "Use up to 64 named objects in tools.")
    tools = []
    for name, policy in profile["tools"].items():
        row = observed.get(name, {})
        state = row.get("state", "unknown")
        release = row.get("version")
        if (
            state not in ("qualified", "missing", "unknown", "unverified")
            or (
                release is not None
                and (
                    not isinstance(release, str)
                    or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.+-]{0,63}", release)
                )
            )
            or (state == "qualified" and not release)
        ):
            reject(
                "invalid-equip-metadata",
                f"Provide a valid state and version for {name}.",
            )
        requirement = policy["requirement"]
        tool = dict(
            id=name, requirement=requirement, reportedState=state, version=release
        )
        if state != "qualified":
            optional = requirement == "optional"
            issue(
                1 if optional else 3,
                "equip-tool-unqualified",
                f"{name} is {state} in the supplied metadata.",
            )
            if optional:
                tool["fallback"] = "bounded repository inspection"
        tools.append(tool)
    return tools


def render(root, stack, profile_id, assets, diagnostics, *, publication=False):
    def issue(exit_code, code, message):
        diagnostics.append(diagnostic(code, message, exit_code))

    profile, agents, pin = pinned_profile(assets, profile_id)
    require_committed_center(stack, root)
    workspace = local_document(root, "workspace.json")
    if workspace is None:
        reject(
            "missing-equip-workspace",
            "Provide a Command Center with workspace.json.",
            3,
        )
    version(workspace, "workspace")
    repositories = list(indexed(workspace, "workspace"))
    workspace_id = workspace.get("workspaceId")
    if not logical(workspace_id) or len(repositories) != 1:
        reject(
            "equip-scope",
            "Equip requires one logical repository in a named Command Center.",
            3,
        )
    name = f"equip.{profile_id}.json"
    inventory = local_document(root, name)
    if inventory is None:
        issue(
            3,
            "missing-equip-metadata",
            f"Missing {name}. The packaged selection remains available for review.",
        )
        inventory = {}
    else:
        version(inventory, "equip metadata")
        if inventory.get("workspaceId") != workspace_id:
            reject(
                "equip-metadata-scope",
                "Equip metadata must name the selected Command Center.",
            )
    rights = inventory.get("rights", {})
    if not isinstance(rights, dict) or any(
        not logical(key) or value not in ("cleared", "denied", "unresolved")
        for key, value in rights.items()
    ):
        reject(
            "invalid-equip-metadata",
            "Report skill rights as cleared, denied or unresolved.",
        )
    rows = catalog(assets)
    pins = {path: digest(raw) for path, raw in assets.items()}
    selections = [closure(rows, agent["stages"].values()) for agent in agents]
    names = set().union(*selections)
    missing = sorted(names - rows.keys())
    skills = [
        selected_skill(rows[name], pins, rights) for name in sorted(names & rows.keys())
    ]
    for name in missing:
        issue(
            3,
            "unknown-equip-skill",
            f"Skill {name} is absent from the packaged catalog.",
        )
    for skill in skills:
        if skill["rights"] != "cleared":
            issue(
                2 if skill["rights"] == "denied" else 3,
                "skill-rights",
                f"Rights for {skill['id']} are {skill['rights']}.",
            )
    conflicts = collisions(
        stack,
        root,
        names,
        {s["id"]: s["pack"] for s in skills},
        inventory,
        issue,
        publication=publication,
    )
    roles = [
        dict(
            id=agent["id"],
            role=agent["role"],
            skillIds=selected,
            selectedSkills=sorted(set(agent["stages"].values())),
            conflicts=[row for row in conflicts if row["skill"] in selected],
            permissions=dict(
                read=repositories,
                candidateWrites=repositories if agent["candidateWrites"] else [],
                publish=False,
                secrets=False,
                globalChanges=False,
            ),
        )
        for agent, selected in zip(agents, selections, strict=True)
    ]
    stages = [
        dict(id=stage, role=agent["id"], skill=skill)
        for agent in agents
        for stage, skill in agent["stages"].items()
    ]
    tools = tools_for(profile, inventory, issue)
    discovery = inventory.get("discovery", "unresolved")
    if discovery not in ("fixture-confirmed", "unresolved", "failed"):
        reject(
            "invalid-equip-metadata",
            "Use fixture-confirmed, unresolved or failed discovery.",
        )
    if discovery != "fixture-confirmed":
        issue(3, "equip-discovery-unresolved", f"Skill discovery is {discovery}.")
    files = {}
    for skill in skills:
        files.update(skill["files"])
        files.update(skill["notices"])
    bundles = {f"assets/skills/{skill['pack']}/{skill['id']}" for skill in skills}
    for path in sorted(files):
        if (
            path.startswith("assets/skills/")
            and "/".join(path.split("/")[:4]) not in bundles
        ):
            issue(
                2,
                "equip-unselected-bundle",
                f"Declare the owning skill dependency for {path}.",
            )
    plan = dict(
        workspace=dict(
            pathSha256=path_binding(root.path), directory=list(identity(root.stat))
        ),
        workspaceSha256=digest(encode(workspace)),
        proposedWrites=[
            dict(path=f"skills/{path}", action="create", sha256=files[path], mode=0o644)
            for path in sorted(files)
        ],
        directories=[
            dict(path=path, action="mkdir", mode=0o700 if path == "skills" else 0o755)
            for path in sorted(
                {
                    str(parent)
                    for path in files
                    for parent in PurePosixPath("skills", path).parents
                    if str(parent) != "."
                }
            )
        ],
        version=1,
        profile=profile_id,
        profileSha256=pin,
        workspaceId=workspace_id,
        repositories=repositories,
        roles=roles,
        stages=stages,
        tools=tools,
        gates=profile["gates"],
        closure=dict(catalogSha256=pins[CATALOG], skills=skills, missing=missing),
        conflicts=conflicts,
        activation=dict(
            reportedDiscovery=discovery,
            enabled=False,
            dispatch=False,
            mode="preview-only",
        ),
        blockers=[item for item in diagnostics if item["exitCode"] >= 2],
    )
    return dict(plan, sha256=digest(encode(plan)))


def plan_equip(values):
    diagnostics = []
    try:
        if values.get("from-selection"):
            from .selected_plan import preview

            with Boundaries() as stack:
                root = stack.open_workspace(values["workspace"], depth_limit=True)
                return [], preview(root, stack, verify_assets())[0]
        assets = verify_assets()
        with Boundaries() as stack:
            root = stack.open_workspace(values["workspace"], depth_limit=True)
            return diagnostics, render(
                root, stack, values["profile"], assets, diagnostics
            )
    except AssetError as error:
        if error.path == "assets/manifest.json" and error.code == "missing-asset":
            diagnostics.append(
                diagnostic(
                    "missing-equip-profile-pin",
                    "The Foundation lock is absent from the distribution.",
                    3,
                )
            )
        elif error.path.startswith(
            ("assets/skills/", "assets/licenses/", "assets/references/")
        ):
            diagnostics.append(diagnostic("invalid-equip-catalog", str(error)))
        else:
            diagnostics.append(diagnostic("equip-profile-pin-mismatch", str(error)))
    except ScopeError as error:
        diagnostics.append(error.diagnostic)
    except (OSError, KeyError, TypeError):
        diagnostics.append(
            diagnostic(
                "equip-input-unavailable", "Local equip inputs could not be read.", 3
            )
        )
    return diagnostics, None
