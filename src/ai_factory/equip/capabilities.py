"""Section 5 capability IDs and read-only coverage for skills and tools."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

TAXONOMY = {
    "discovery": ("research", "requirements", "stakeholder-questions"),
    "planning": ("specifications", "architecture", "backlog-decomposition"),
    "delivery": ("implementation", "tdd", "debugging", "migration"),
    "verification": (
        "acceptance",
        "integration",
        "mutation",
        "properties",
        "formal-verification",
    ),
    "evidence": ("collection", "provenance", "impact-analysis", "handoff"),
    "quality": ("code-review", "maintainability", "dependencies"),
    "security": ("secure-implementation", "compliance", "defensive-review"),
    "design": ("ui", "accessibility", "interaction-design"),
    "operations": ("observability", "incident-investigation", "deployment-readiness"),
    "product": ("validation", "prioritization", "pricing", "positioning"),
    "governance": ("constraints", "approvals", "ownership"),
    "learning": ("retrospectives", "skill-evaluation", "maintenance"),
}
CAPABILITY_IDS = frozenset(
    f"{domain}.{name}" for domain, names in TAXONOMY.items() for name in names
)


def canonical_id(capability: str) -> str:
    # Section 4's example manifest predates the separate evidence domain.
    if capability == "verification.evidence":
        return "evidence.collection"
    return capability


@dataclass(frozen=True)
class Coverage:
    providers: dict[str, tuple[str, ...]]
    unmet: tuple[str, ...]


def coverage(needs: Iterable[str], providers: Mapping[str, Iterable[str]]) -> Coverage:
    """Match explicit declarations, preserving extension IDs and all alternatives."""
    matches: dict[str, set[str]] = {canonical_id(need): set() for need in needs}
    for provider, declarations in providers.items():
        for declaration in declarations:
            capability = canonical_id(declaration)
            if capability in matches:
                matches[capability].add(provider)

    covered = {}
    unmet = []
    for capability, candidates in sorted(matches.items()):
        if candidates:
            covered[capability] = tuple(sorted(candidates))
        else:
            unmet.append(capability)
    return Coverage(covered, tuple(unmet))
