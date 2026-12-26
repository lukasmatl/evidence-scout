"""Static recommendation rules. Installation always requires a separate decision."""

import stat

from ..planning.assessment import Inspection, normalize
from ..utils.diagnostics import diagnostic
from ..utils.scope import Boundaries, ScopeError
from .bundled import bundled_catalog
from .capabilities import CAPABILITY_IDS, canonical_id, coverage
from .inspect_skills import inspect_skills

ACTIONABLE = {"include", "reuse", "consider"}


def rank(
    skills, signals, installations, goals=(), agents=(), decisions=None, *, common=None
):
    decisions = decisions or {}
    present = {s["id"] for s in signals if s["state"] == "present"}
    owner = {s["id"]: s["value"] for s in signals if s["id"].startswith("owner.")}
    objectives = set(goals) | set(owner.get("owner.objectives", []))
    tools = set(agents) or set(owner.get("owner.agents", []))
    stage = owner.get("owner.stage")
    scope = owner.get("owner.preferences.installationScope", "project")
    installed = {
        i["id"]: i["scope"]
        for i in installations
        if i["compatible"]
        and not i["shadowed"]
        and (
            i["scope"] == "project"
            or owner.get("owner.preferences.reuseGlobalSkills", True)
        )
    }
    providers = {
        s["id"]: {
            canonical_id(c) for c in (s["metadata"] or {}).get("capabilities", [])
        }
        for s in skills
    }
    needs = {c for c in CAPABILITY_IDS if c.split(".")[0] in objectives}
    needs.update(canonical_id(g) for g in objectives if "." in g)
    rows = []
    for skill in skills:
        name = skill["id"]
        m = skill["metadata"]
        caps = providers[name]
        evidence = present.intersection(m["applicability"]["any"]) if m else set()
        explicit = name in decisions.get("include", []) or name in objectives
        if m:
            explicit |= bool(objectives.intersection(m["workflows"] + m["lifecycle"]))
        if explicit or evidence:
            needs.update(caps)
        rows.append(
            dict(
                skillId=name,
                capabilities=sorted(caps),
                evidence=sorted(evidence),
                reasons=[],
                missingPrerequisites=[],
                alternatives=[],
                relevance=0,
                confidence="unknown",
                readiness="unknown",
                recommendation="unknown",
                installation=dict(scope=scope, action="pending"),
            )
        )
    matches = coverage(needs, providers)
    # Evaluate installations first so only reusable skills affect later scores.
    claimed = set()
    for row in sorted(rows, key=lambda row: row["skillId"] not in installed):
        name = row["skillId"]
        m = next(s["metadata"] for s in skills if s["id"] == name)
        relevant = needs.intersection(providers[name])
        row["alternatives"] = sorted(
            set().union(*(matches.providers[c] for c in relevant)) - {name}
        )
        reasons = row["reasons"]
        if name in decisions.get("exclude", []):
            row["recommendation"] = "exclude"
            reasons.append("Owner exclusion")
            continue
        if name in decisions.get("include", []) or name in objectives:
            reasons.append(f"Owner requested {name}")
        if not m:
            reasons.append(
                "Missing skill manifest. Provide capability metadata to assess fit."
            )
            continue
        objective = bool(
            objectives.intersection(
                [
                    name,
                    *m["workflows"],
                    *m["lifecycle"],
                    *relevant,
                    *(c.split(".")[0] for c in relevant),
                ]
            )
        ) or name in decisions.get("include", [])
        compatible = bool(tools.intersection(m["agents"]))
        lifecycle = stage in m["lifecycle"] or bool(
            objectives.intersection(m["lifecycle"])
        )
        missing = (set(m["prerequisites"]["required"]) - present) | (
            set(m["relationships"].get("requires", [])) - installed.keys()
        )
        row["missingPrerequisites"] = sorted(missing)
        row["readiness"] = "blocked" if missing else "ready"
        row["confidence"] = (
            "high"
            if objective
            else "medium"
            if relevant or row["evidence"]
            else "unknown"
        )
        for condition, points, label in [
            (objective, 30, "Owner objective"),
            (row["evidence"], 25, "Repository evidence"),
            (relevant - claimed, 20, "Unfulfilled capability"),
            (lifecycle, 15, "Lifecycle"),
            (compatible, 10, "Compatible agent"),
            (
                relevant and relevant <= claimed and name not in installed,
                -25,
                "Redundant capability",
            ),
            (
                m["maintenance"] != "low" and name not in installed,
                -10,
                "Additional maintenance",
            ),
            (
                m["risk"]["network"] and name not in installed,
                -20,
                "Additional infrastructure",
            ),
        ]:
            if condition:
                row["relevance"] += points
                reasons.append(f"{label} ({points:+})")
        if relevant:
            reasons.append(
                "Requested or inferred capabilities: " + ", ".join(sorted(relevant))
            )
        if not row["evidence"] and m["applicability"]["any"]:
            reasons.append(
                "No matching repository evidence. Check "
                + ", ".join(sorted(m["applicability"]["any"]))
            )
        if (
            (tools and m["agents"] and not compatible)
            or (owner.get("owner.constraints.offlineFirst") and m["risk"]["network"])
            or installed.get(name, scope) not in m["installation"]["scopes"]
            or set(installed).intersection(m["relationships"].get("conflicts", []))
        ):
            category = "exclude"
            reasons.append(
                "Incompatible agent, scope, network policy or installed skill"
            )
            row["readiness"] = "blocked"
        elif name in decisions.get("defer", {}):
            category = "defer"
            reasons.append("Owner deferred")
        elif not (objective or relevant or lifecycle or row["evidence"]):
            category = "exclude" if objectives else "unknown"
            reasons.append("No matching objective or evidence")
        elif missing:
            category = "blocked"
            reasons.append("Provide prerequisites: " + ", ".join(sorted(missing)))
        elif name in installed:
            category = "reuse"
            claimed.update(relevant)
            row["installation"] = dict(scope=installed[name], action="reuse")
        elif stage and m["lifecycle"] and not lifecycle:
            category = "defer"
            reasons.append("Different lifecycle stage")
        else:
            category = "include" if row["relevance"] >= 50 else "consider"
        row["recommendation"] = category
    rows.sort(key=lambda r: (-r["relevance"], r["skillId"]))
    available = {row["skillId"] for row in rows if row["recommendation"] in ACTIONABLE}
    for row in rows:
        row["alternatives"] = sorted(available.intersection(row["alternatives"]))
        if row["recommendation"] == "include":
            caps = needs.intersection(row["capabilities"])
            if caps and caps <= claimed:
                row["recommendation"] = "consider"
                row["reasons"].append("Already covered by another provider")
            claimed.update(caps)
    if common is not None:
        rows = [row for row in rows if row["skillId"] in common & available]
    return dict(recommendations=rows, unmetCapabilities=_unmet(needs, rows))


def _unmet(needs, rows):
    eligible = {
        row["skillId"]: row["capabilities"]
        for row in rows
        if row["recommendation"] in ACTIONABLE
    }
    return list(coverage(needs, eligible).unmet)


def recommend(values):
    workspace = values.get("workspace", ".")
    errors, items = inspect_skills(workspace)
    if errors:
        return errors, {}
    errors, skills = bundled_catalog()
    if errors:
        return errors, {}
    try:
        with Boundaries() as stack:
            root = stack.open_workspace(workspace, depth_limit=True)
            inspection = Inspection(stack, root, [])

            def assess(local, repo, installations, folder=".factory", common=None):
                signals = normalize(
                    repo, local.inspect(), local.owner_intent("intent.json", folder)
                )
                decisions = local.owner_intent("skills.selection.json", folder)
                if not isinstance(decisions, dict):
                    decisions = {}
                for key in ("include", "exclude"):
                    if not isinstance(decisions.get(key), list):
                        decisions[key] = []
                if not isinstance(decisions.get("defer"), dict):
                    decisions["defer"] = {}
                return rank(
                    skills,
                    signals,
                    installations,
                    values.get("goal", []),
                    values.get("agent", []),
                    decisions,
                    common=common,
                )

            if inspection.directory(("command-center", "repositories")) is None:
                return [], assess(inspection, "repo-1", items)

            repositories = {}
            common = None
            for name in sorted(root.list_names()):
                if name.startswith(".") or name == "command-center":
                    continue
                info = root.entry(name)
                if not info or not stat.S_ISDIR(info.st_mode):
                    continue
                child = stack.directory(root, name)
                if child.entry(".git") is None:
                    continue
                errors, installed = inspect_skills(child.path)
                if errors:
                    return errors, {}
                local = Inspection(stack, child, [])
                report = assess(local, name, installed)
                report["findings"] = local.findings
                repositories[name] = report
                eligible = {
                    row["skillId"]
                    for row in report["recommendations"]
                    if row["recommendation"] in ACTIONABLE
                }
                common = eligible if common is None else common & eligible

            shared = assess(
                inspection, "workspace", items, "command-center", common or set()
            )
            return [], dict(shared, repositories=repositories)
    except ScopeError as error:
        return [error.diagnostic], {}
    except OSError as error:
        return [diagnostic("equip-recommend", str(error), 2)], {}
