"""Bind pending acceptance criteria to policy-owned gates."""

import hashlib
from dataclasses import dataclass

from code_scout.core.errors import ConfigError
from code_scout.verification.policy import VerificationProfile, load_verification_policy
from scout_runner.policy import Policy
from scout_runner.stories import Plan


@dataclass(frozen=True)
class Binding:
    story_id: str
    ordinal: int
    text_sha256: str
    gates: tuple[str, ...]


def selected_profile(policy: Policy) -> VerificationProfile:
    try:
        profiles = load_verification_policy(policy.policy).profiles
    except ConfigError as exc:
        raise ValueError(f"{policy.policy}: {exc}") from exc
    if policy.profile not in profiles:
        raise ValueError(f"Unknown verification profile {policy.profile}")
    return profiles[policy.profile]


def bind_coverage(
    plan: Plan, policy: Policy, profile: VerificationProfile
) -> tuple[Binding, ...]:
    scopes = dict(policy.stories)
    allowed = {gate.id for gate in profile.gates}
    bindings = []
    for story in plan.stories:
        if story.inherited:
            continue
        scope = scopes.get(story.id)
        if scope is None or len(scope.criteria) != len(story.acceptance_criteria):
            raise ValueError(
                f"stories.{story.id}.criteria: expected one mapping per criterion"
            )
        for index, criterion in enumerate(story.acceptance_criteria):
            gates = scope.criteria[index]
            for gate in gates:
                if gate not in allowed:
                    raise ValueError(
                        f"stories.{story.id}.criteria[{index}]: unknown gate {gate}"
                    )
            digest = hashlib.sha256(criterion.encode()).hexdigest()
            bindings.append(Binding(story.id, index, digest, gates))
    return tuple(bindings)
