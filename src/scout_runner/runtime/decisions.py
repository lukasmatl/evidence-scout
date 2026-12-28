"""Pure story decisions over the controller's current observations."""

from dataclasses import dataclass
from enum import StrEnum

from code_scout.verification.contracts import (
    Applicability,
    GateOutcome,
    GateResult,
    VerificationOutcome,
)

from .events import Candidate, Checks


class Action(StrEnum):
    QUIESCE = "quiesce"
    BLOCK = "block"
    LAUNCH = "launch"
    VERIFY = "verify"
    INVESTIGATE = "investigate"
    REPAIR = "repair"
    FAIL = "fail"
    FINISH = "finish"
    ACCEPT = "accept"


@dataclass(frozen=True)
class Failure:
    candidate: Candidate
    gate_ids: tuple[str, ...]
    normalized_diagnostics: str


@dataclass(frozen=True)
class Decision:
    action: Action
    reason: str = ""
    provider: str | None = None
    failure: Failure | None = None


@dataclass(frozen=True, kw_only=True)
class Turn:
    providers: tuple[str, ...]
    max_turns: int
    launches: int  # Includes failed starts and investigations.
    time_remaining: bool
    applicability: Applicability
    preflight: Checks
    required_ids: tuple[str, ...]
    cancelled: bool = False
    writer_uncertain: bool = False
    blocker: str | None = None
    provider_success: bool = False
    changed: bool = False
    candidate: Candidate | None = None
    outcome: VerificationOutcome | None = None
    gates: tuple[GateResult, ...] = ()
    checks: Checks | None = None
    can_resolve_gap: bool = False
    investigated: bool = False
    reproducible: bool = False
    normalized_diagnostics: str = ""
    previous_failure: Failure | None = None
    receipt_current: bool | None = None  # None until finish is attempted.


def decide(turn: Turn) -> Decision:
    if turn.cancelled or turn.writer_uncertain:
        return Decision(
            Action.QUIESCE, "cancelled" if turn.cancelled else "writer uncertain"
        )
    if turn.blocker is not None:
        return Decision(Action.BLOCK, turn.blocker)
    if (
        turn.applicability is not Applicability.MATCHES
        or turn.outcome is VerificationOutcome.INVALIDATED
    ):
        return Decision(Action.BLOCK, "candidate applicability")
    if turn.preflight.denials:
        return Decision(Action.BLOCK, turn.preflight.denials[0].reason)
    if not turn.providers or not turn.required_ids:
        return Decision(Action.BLOCK, "missing provider or coverage")

    exhausted = not turn.time_remaining or turn.launches >= turn.max_turns
    provider = turn.providers[min(turn.launches, len(turn.providers) - 1)]
    if turn.candidate is None:
        if turn.provider_success or turn.changed:
            return Decision(Action.VERIFY)
        if exhausted:
            return Decision(Action.FAIL, "launch budget exhausted")
        return Decision(Action.LAUNCH, provider=provider)

    gates = {gate.id: gate for gate in turn.gates}
    if len(gates) != len(turn.gates) or any(
        gate.candidate_digest != turn.candidate.digest for gate in turn.gates
    ):
        return Decision(Action.BLOCK, "ambiguous or stale gate evidence")
    required = tuple(
        dict.fromkeys(
            turn.required_ids + tuple(gate.id for gate in turn.gates if gate.required)
        )
    )
    if turn.outcome is VerificationOutcome.ERROR or any(
        gates[key].outcome is GateOutcome.ERROR for key in required if key in gates
    ):
        return Decision(Action.BLOCK, "verification infrastructure failure")
    if (
        turn.checks is None
        or turn.outcome is VerificationOutcome.INCOMPLETE
        or (
            turn.outcome is not VerificationOutcome.VERIFIED
            and turn.outcome is not VerificationOutcome.FAILED
        )
        or any(
            key not in gates
            or not gates[key].evidence_complete
            or gates[key].persistence_error is not None
            or (
                gates[key].outcome is not GateOutcome.PASS
                and gates[key].outcome is not GateOutcome.FAIL
            )
            for key in required
        )
    ):
        if turn.can_resolve_gap and not turn.investigated and not exhausted:
            return Decision(Action.INVESTIGATE, provider=provider)
        return Decision(Action.BLOCK, "missing required evidence")

    failed = tuple(
        sorted(key for key in required if gates[key].outcome is GateOutcome.FAIL)
    )
    if failed:
        failure = Failure(turn.candidate, failed, turn.normalized_diagnostics)
        if failure == turn.previous_failure:
            return Decision(Action.FAIL, "no progress", failure=failure)
        if not turn.reproducible:
            return Decision(Action.BLOCK, "unconfirmed failure", failure=failure)
        if exhausted:
            return Decision(Action.FAIL, "repair budget exhausted", failure=failure)
        return Decision(Action.REPAIR, provider=provider, failure=failure)
    if turn.checks.denials:
        return Decision(Action.FAIL, turn.checks.denials[0].reason)
    if turn.outcome is not VerificationOutcome.VERIFIED or not turn.provider_success:
        return Decision(Action.BLOCK, "unsuccessful verification or provider")
    if turn.receipt_current is None:
        return Decision(Action.FINISH)
    if turn.receipt_current is not True:
        return Decision(Action.BLOCK, "stale receipt")
    return Decision(Action.ACCEPT)
