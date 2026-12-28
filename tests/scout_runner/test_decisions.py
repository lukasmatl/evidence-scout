from dataclasses import replace

import pytest

from code_scout.verification.contracts import (
    Applicability,
    GateOutcome,
    GateResult,
    VerificationOutcome,
)
from scout_runner.runtime.decisions import Action, Turn, decide
from scout_runner.runtime.events import Candidate, Checks, Finding

ready = Turn(
    providers=("first", "second"),
    max_turns=3,
    launches=0,
    time_remaining=True,
    applicability=Applicability.MATCHES,
    preflight=Checks(()),
    required_ids=("test",),
)
gate = GateResult(id="test", candidate_digest="abc", outcome=GateOutcome.PASS)
verified = replace(
    ready,
    launches=1,
    provider_success=True,
    candidate=Candidate("abc"),
    gates=(gate,),
    outcome=VerificationOutcome.VERIFIED,
    checks=Checks((), (Finding("review", "lead"),)),
    receipt_current=True,
)
broken = replace(
    verified,
    gates=(replace(gate, outcome=GateOutcome.FAIL),),
    outcome=VerificationOutcome.FAILED,
    reproducible=True,
)


@pytest.mark.parametrize(
    ("turn", "action"),
    [
        (ready, Action.LAUNCH),
        (replace(ready, launches=3), Action.FAIL),
        (replace(ready, changed=True), Action.VERIFY),
        (replace(ready, provider_success=True), Action.VERIFY),
        (replace(broken, cancelled=True, blocker="scope"), Action.QUIESCE),
        (replace(broken, writer_uncertain=True), Action.QUIESCE),
        (replace(broken, applicability=Applicability.UNKNOWN), Action.BLOCK),
        (
            replace(broken, preflight=Checks((Finding("policy", "invalid"),))),
            Action.BLOCK,
        ),
        (
            replace(broken, required_ids=("test", "missing"), can_resolve_gap=True),
            Action.INVESTIGATE,
        ),
        (
            replace(verified, gates=(), can_resolve_gap=True, investigated=True),
            Action.BLOCK,
        ),
        (replace(verified, gates=(replace(gate, outcome="PASS"),)), Action.BLOCK),
        (
            replace(verified, gates=(replace(gate, outcome=GateOutcome.ERROR),)),
            Action.BLOCK,
        ),
        (
            replace(verified, gates=(replace(gate, candidate_digest="old"),)),
            Action.BLOCK,
        ),
        (replace(verified, checks=Checks((Finding("hook", "failed"),))), Action.FAIL),
        (replace(verified, receipt_current=None), Action.FINISH),
        (replace(verified, receipt_current=False), Action.BLOCK),
        (verified, Action.ACCEPT),
    ],
)
def test_precedence(turn, action):
    assert decide(turn).action is action


def test_repair_uses_last_provider_and_stops_on_repeat():
    repair = decide(replace(broken, launches=2))
    assert repair.action is Action.REPAIR
    assert repair.provider == "second"
    repeat = replace(broken, launches=2, previous_failure=repair.failure)
    assert decide(repeat).action is Action.FAIL
    assert (
        decide(replace(repeat, normalized_diagnostics="different")).action
        is Action.REPAIR
    )
    assert decide(replace(broken, launches=3)).action is Action.FAIL


def test_investigation_consumes_launch_budget():
    gap = replace(verified, gates=(), can_resolve_gap=True)
    assert decide(gap).provider == "second"
    assert decide(replace(gap, launches=3)).action is Action.BLOCK
