"""Read-only resolution of normalized owner or agent choices."""

import sys

from scout_core.storage import storage_path

from ..resources.asset_store import AssetError, verify_assets
from ..utils.diagnostics import diagnostic
from ..utils.scope import Boundaries, ScopeError, digest
from ..utils.serialization import encode
from .bundled import bundled_catalog
from .capabilities import canonical_id, coverage
from .equip_plan import catalog, local_document, pinned_profile
from .inspect_skills import inspect_skills
from .selection import read_selection


def problem(code, skill, dependency):
    return dict(
        diagnostic(code, f"{skill}: {code} ({dependency})"),
        skill=skill,
        dependency=dependency,
        resolution="owner-decision-required",
    )


WORKFLOWS = {
    "discovery": ("discovery.research", "discovery.requirements", "product.validation"),
    "planning": (
        "planning.architecture",
        "planning.specifications",
        "planning.backlog-decomposition",
    ),
    "delivery": ("delivery.implementation", "delivery.tdd", "delivery.debugging"),
    "verification": (
        "verification.acceptance",
        "evidence.handoff",
        "verification.integration",
        "quality.code-review",
    ),
    "maintenance": ("evidence.impact-analysis", "verification.integration"),
    "production": ("operations.observability", "operations.deployment-readiness"),
    "security": ("security.defensive-review", "security.compliance"),
    "design": ("design.interaction-design", "design.ui", "design.accessibility"),
    "business": ("discovery.research", "product.pricing", "product.positioning"),
}


def compose(selection, manifests):
    from .capabilities import canonical_id, coverage

    needs = {
        cap for profile in selection["profiles"] for cap in WORKFLOWS.get(profile, ())
    }
    blocked = set(selection["exclude"]) | set(selection["defer"])
    roots = set(selection["include"]) - blocked - set(selection["reuse"])
    providers = {
        name: {canonical_id(cap) for cap in metadata.get("capabilities", [])}
        for name, metadata in manifests.items()
        if name not in blocked
    }
    for name in roots.union(selection["reuse"]):
        needs.difference_update(providers.get(name, ()))
    matches = coverage(needs, providers)
    for cap in sorted(matches.providers):
        if cap in needs and matches.providers[cap]:
            name = min(matches.providers[cap])
            roots.add(name)
            needs.difference_update(providers[name])
    return sorted(roots), sorted(needs)


def resolve(selection, manifests, installations, tools, platform=sys.platform):
    settings = selection["settings"]
    roots = set(selection["include"] + selection["reuse"])
    excluded = set(selection["exclude"]) | set(selection["defer"])
    existing = {row["id"]: row for row in installations if not row["shadowed"]}
    installed = {name for name, row in existing.items() if row["compatible"]}
    selected = set(roots)
    errors = []
    bindings = {}
    providers = {name: data.get("capabilities", []) for name, data in manifests.items()}
    for name, row in sorted(tools.items()):
        if not isinstance(row, dict):
            raise ValueError("Invalid tool inventory")
        if row.get("state") == "qualified":
            caps = row.get("capabilities", [])
            if not isinstance(caps, list) or not all(isinstance(c, str) for c in caps):
                raise ValueError("Invalid tool capabilities")
            providers["tool:" + name] = caps

    def relations(name, key):
        return manifests.get(name, {}).get("relationships", {}).get(key, [])

    def check(parent, name):
        if name in excluded:
            return problem("excluded-required-dependency", parent, name)
        if name not in manifests:
            return problem("unknown-skill", parent, name)
        if name in existing and name not in installed:
            return problem("incompatible-or-unmanaged-installation", parent, name)
        if name in selection["reuse"] and name not in installed:
            return problem("missing-installation", parent, name)
        data = manifests[name]
        scope = existing[name]["scope"] if name in installed else settings["scope"]
        for key, value, allowed in (
            ("agent", settings["agent"], data.get("agents")),
            ("platform", platform, data.get("platforms")),
            ("scope", scope, data.get("installation", {}).get("scopes")),
        ):
            if allowed is not None and value not in allowed:
                return problem("unsupported-" + key, name, value)
        for other in sorted((selected | set(existing)) - {name}):
            if other in relations(name, "conflicts") or name in relations(
                other, "conflicts"
            ):
                return problem("skill-conflict", name, other)
        return None

    def cost(name):
        pending = [name]
        seen = set()
        while pending:
            item = pending.pop()
            if item not in seen and item not in selected and item not in installed:
                seen.add(item)
                pending.extend(relations(item, "requires"))
        return len(seen)

    def rank(name):
        return (
            name not in installed,
            name not in roots,
            not name.startswith("tool:"),
            cost(name),
            name,
        )

    done = set()

    def visit(parent, name, path):
        if name in path:
            return problem("mandatory-cycle", parent, name)
        if name in done:
            return None
        issue = check(parent, name)
        if issue:
            return issue
        selected.add(name)
        path = path + (name,)
        for dep in sorted(relations(name, "requires")):
            issue = visit(name, dep, path)
            if issue:
                return issue
        needs = manifests[name].get("prerequisites", {}).get("required", [])
        for need in sorted(map(canonical_id, needs)):
            if need.startswith("tool."):
                if "tool:" + need[5:] not in providers:
                    return problem("missing-tool", name, need)
                continue
            candidates = sorted(
                coverage([need], providers).providers.get(need, ()), key=rank
            )
            failures = []
            for candidate in candidates:
                before = selected.copy(), done.copy(), bindings.copy()
                issue = None
                if not candidate.startswith("tool:"):
                    issue = visit(name, candidate, path)
                if not issue:
                    bindings[name, need] = candidate
                    break
                for state, old in zip((selected, done, bindings), before, strict=True):
                    state.clear()
                    state.update(old)
                failures.append(issue)
            else:
                return dict(problem("blocked-capability", name, need), causes=failures)
        done.add(name)
        return None

    for name in sorted(roots):
        issue = visit(name, name, ())
        if issue:
            errors.append(issue)
    added = sorted(selected - roots - installed)
    if added and not errors:
        errors.append(diagnostic("dependency-review-required", ", ".join(added), 3))
    active = {name: providers.get(name, []) for name in selected | installed}
    matches = coverage([cap for caps in active.values() for cap in caps], active)
    return errors, dict(
        skills=sorted(selected),
        reviewRequired=added,
        reused=sorted(selected & installed),
        providers=[
            dict(skill=s, capability=c, provider=p)
            for (s, c), p in sorted(bindings.items())
        ],
        duplicates={
            c: list(ids) for c, ids in matches.providers.items() if len(ids) > 1
        },
    )


def resolve_skills(values, *, planning=False, reassessing=False):
    errors, rows = bundled_catalog()
    if errors:
        return errors, {}
    errors, installed = inspect_skills(values.get("workspace", "."))
    if errors:
        return errors, {}
    errors, report = read_selection(values, rows, installed)
    if errors:
        return errors, {}
    selection = report["selection"]
    try:
        assets = verify_assets()
        tools = {}
        roots = set(selection["include"])
        with Boundaries() as stack:
            root = stack.open_workspace(values.get("workspace", "."), depth_limit=True)
            for profile in selection["profiles"]:
                if profile in WORKFLOWS:
                    continue
                _, roles, _ = pinned_profile(assets, profile)
                for role in roles:
                    roots.update(role["stages"].values())
                inventory = local_document(root, f"equip.{profile}.json")
                if inventory is not None:
                    observed = inventory.get("tools", {})
                    if not isinstance(observed, dict):
                        raise ValueError("Invalid tool inventory")
                    for name, row in observed.items():
                        if tools.setdefault(name, row) != row:
                            raise ValueError(f"Contradictory tool inventory: {name}")
        original = dict(selection)
        selection["include"] = sorted(roots)
        pinned = catalog(assets)
        manifests = {}
        for row in rows:
            name = row["id"]
            metadata = dict(row["metadata"] or {})
            relations = dict(metadata.get("relationships", {}))
            relations["requires"] = sorted(
                set(relations.get("requires", [])) | set(pinned[name]["dependencies"])
            )
            metadata["relationships"] = relations
            manifests[name] = metadata
        selection["include"], unmet = compose(selection, manifests)
        errors, result = resolve(selection, manifests, installed, tools)
        if selection["profiles"]:
            result["unmetCapabilities"] = unmet
        if reassessing:
            return reassess(values, original, result, errors, manifests, assets)
        if values.get("save") and not errors:
            return persist(values, original, result, manifests, assets)
        if planning:
            return errors, dict(
                selection=original,
                resolution=result,
                graph={s: manifests[s] for s in result["skills"]},
            )
        return errors, {"resolution": result}
    except ScopeError as error:
        return [error.diagnostic], {}
    except (
        AssetError,
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
    ) as error:
        return [diagnostic("equip-resolve", str(error))], {}


def persist(values, selection, result, manifests, assets):
    from .equip_plan import CATALOG

    lock = dict(
        schemaVersion=1,
        selectionSha256=digest(encode(selection)),
        catalogSha256=digest(assets[CATALOG]),
        resolution=result,
        graph={name: manifests[name] for name in result["skills"]},
    )
    documents = {
        "skills.selection.json": encode(selection),
        "skills.lock.json": encode(lock),
    }
    with Boundaries() as stack:
        root = stack.open_workspace(values.get("workspace", "."), depth_limit=True)
        folder = storage_path("factory", workspace=root.path, create=True)
        parent = stack.directory(stack.directory(root, folder.parent.name), folder.name)
        pending = {}
        for name, data in documents.items():
            if parent.entry(name) is None:
                pending[name] = data
            elif parent.read(name, len(data) + 1, single_link=True)[0] != data:
                raise ValueError(f"Existing {name} differs")
        for name, data in pending.items():
            parent.write_new(name, data)
    return [], dict(
        selection=selection,
        resolution=result,
        lock=lock,
        writeSet=[str(folder.relative_to(root.path) / name) for name in pending],
    )


def reassess(values, selection, result, errors, manifests, assets):
    import json

    from .equip_plan import CATALOG
    from .recommend import recommend

    with Boundaries() as stack:
        root = stack.open_workspace(values.get("workspace", "."), depth_limit=True)
        parent = root
        for part in (
            storage_path("factory", workspace=root.path).relative_to(root.path).parts
        ):
            parent = stack.directory(parent, part)
        lock = json.loads(parent.read("skills.lock.json", 4194304, single_link=True)[0])
    previous = lock["resolution"]
    if lock["schemaVersion"] != 1 or any(
        not isinstance(previous[key], list)
        or not all(isinstance(item, str) for item in previous[key])
        for key in ("skills", "reused")
    ):
        raise ValueError("Invalid skill lock")
    issues, current = recommend(dict(values, agent=[selection["settings"]["agent"]]))
    if issues:
        return issues, {}
    before = set(previous["skills"])
    after = set(result["skills"])
    drift = dict(
        unmetCapabilities=current["unmetCapabilities"],
        selectionChanged=lock["selectionSha256"] != digest(encode(selection)),
        catalogChanged=lock["catalogSha256"] != digest(assets[CATALOG]),
        added=sorted(after - before),
        removed=sorted(before - after),
        lostReuse=sorted(set(previous["reused"]) - set(result["reused"])),
        changedSkills=sorted(
            name for name in before & after if lock["graph"][name] != manifests[name]
        ),
        resolutionChanged=previous != result,
        newRecommendations=[
            row["skillId"]
            for row in current["recommendations"]
            if row["skillId"] not in before
            and row["recommendation"] in ("include", "consider", "reuse")
        ],
    )
    return errors, dict(
        current,
        selection=selection,
        resolution=result,
        drift=drift,
        changed=bool(errors or any(drift.values())),
        writeSet=[],
    )
