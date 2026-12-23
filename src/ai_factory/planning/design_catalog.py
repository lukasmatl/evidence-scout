"""Foundation design catalog definitions."""

from ..resources.asset_store import verify_assets
from ..utils.scope import digest

GROUPS = {
    "knowledge": {
        "architecture": [
            "knowledge/architecture.md",
            "Evidence of component boundaries",
            "Refresh after boundary changes",
        ],
        "conventions": [
            "knowledge/conventions.md",
            "Observed team practices",
            "Refresh when conventions change",
        ],
        "decisions": [
            "knowledge/decisions.md",
            "Existing ADRs or recorded decisions",
            "Index new decisions",
        ],
        "dependencies": [
            "knowledge/dependencies.md",
            "Evidence for each dependency edge",
            "Refresh after dependency changes",
        ],
        "domain": [
            "knowledge/domain.md",
            "Owner review of terms and invariants",
            "Update as terminology changes",
        ],
        "quickstart": [
            "FACTORY.md",
            "Confirmed setup and cleanup steps",
            "Refresh when setup changes",
        ],
        "search": [
            "",
            "Labeled queries and a later benchmark",
            "Keep benchmark queries representative",
        ],
    },
    "agents": {
        "agent-guide": [
            "FACTORY.md",
            "Known project entry points",
            "Update when entry points move",
        ],
        "roles": [
            "agents/roles.md",
            "Defined author and reviewer responsibilities",
            "Review responsibilities when ownership changes",
        ],
        "skills": [
            "agents/skills.md",
            "Host compatibility and rights review",
            "Review changes to skills and host support",
        ],
    },
    "planning": {
        "criteria": [
            "verification/criteria.md",
            "Observable acceptance outcomes",
            "Revise when requirements change",
        ],
        "tasks": [
            "backlog/tasks.json",
            "Owner-defined scope and outcomes",
            "Keep open handoffs current",
        ],
    },
    "verification": {
        "accessibility": [
            "verification/accessibility.md",
            "Supported assistive or keyboard interactions",
            "Review scenarios when UI changes",
        ],
        "api": [
            "verification/api.md",
            "Endpoint contracts and representative assertions",
            "Update alongside contract changes",
        ],
        "browser": [
            "verification/browser.md",
            "Supported browser, runner and observed check result",
            "Maintain scenarios and browser support",
        ],
        "integration": [
            "verification/integration.md",
            "Service fixtures and cleanup procedure",
            "Maintain service fixtures",
        ],
        "mobile": [
            "verification/mobile.md",
            "Supported device and viewport targets",
            "Maintain the device matrix",
        ],
        "properties": [
            "verification/properties.md",
            "Test oracle and input domain",
            "Update invariants as behavior changes",
        ],
        "unit": [
            "verification/unit.md",
            "Supported runner and representative unit cases",
            "Update when checks or commands change",
        ],
    },
    "operations": {
        "ci": [
            "governance/ci.md",
            "Existing CI or owner-defined merge policy",
            "Refresh when CI or merge policy changes",
        ],
        "handoff": [
            "evidence/handoff.md",
            "Reproducible checks and sanitized evidence",
            "Refresh for each handoff",
        ],
        "maintenance": [
            "governance/maintenance.md",
            "Review owner and cadence",
            "Review tool and skill versions on schedule",
        ],
        "provenance": [
            "evidence/provenance.md",
            "Attribution and retention rules",
            "Review when contributors or rules change",
        ],
        "remote": [
            "",
            "Phase 3 and qualified isolation",
            "Revisit when dispatch is qualified",
        ],
    },
}
PRESETS = {
    "lean": ["quickstart", "agent-guide"],
    "feature-delivery": ["quickstart", "agent-guide", "tasks", "criteria", "handoff"],
    "review": ["criteria", "handoff", "ci"],
    "custom": [],
}

BUNDLE = "assets/skills/factory/command-center-design"
CATALOG = BUNDLE + "/references/options.md"
SKILL = BUNDLE + "/SKILL.md"


def catalog():
    assets = verify_assets()
    raw = assets[CATALOG]
    benefits = {}
    for line in raw.decode().splitlines():
        if line.startswith("| "):
            _, key, benefit, *_ = line.split("|")
            benefits[key.strip()] = benefit.strip()
    groups = {}
    options = {}
    for group, entries in GROUPS.items():
        groups[group] = []
        for key, (file, prerequisites, maintenance) in entries.items():
            option = dict(
                id=key,
                why=benefits[key],
                prerequisites=prerequisites,
                maintenance=maintenance,
                files=[file] if file else [],
                requires=["browser"] if key in ("accessibility", "mobile") else [],
            )
            groups[group].append(option)
            options[key] = option
    return groups, options, digest(raw), assets
