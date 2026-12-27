"""Local descriptive summaries for factory-evaluate-skills trial evidence.

Keep each frozen scenario, host, model and trial arm separate. Pass findings
to factory-maintain-skills for human review. Counts imply no causal effect.
"""

from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class Trial:
    """One eligible task for a skill. None indicates missing evidence."""

    skill_id: str
    invocations: int | None = None
    independently_verified: bool | None = None


@dataclass(frozen=True)
class Effectiveness:
    eligible_tasks: int
    invocation_measurements: int
    invocations: int | None
    verified_outcomes: int
    successes: int


def evaluate(
    trials: Iterable[Trial], *, enabled: bool = False
) -> dict[str, Effectiveness]:
    """Summarize owner-supplied local records without collecting telemetry."""
    if not enabled:
        return {}

    groups: dict[str, list[Trial]] = {}
    for trial in trials:
        count = trial.invocations
        if count is not None and (type(count) is not int or count < 0):
            raise ValueError("Expected a nonnegative invocation count")
        groups.setdefault(trial.skill_id, []).append(trial)

    report = {}
    for skill, tasks in sorted(groups.items()):
        counts = [t.invocations for t in tasks if t.invocations is not None]
        outcomes = [
            t.independently_verified
            for t in tasks
            if t.independently_verified is not None
        ]
        report[skill] = Effectiveness(
            eligible_tasks=len(tasks),
            invocation_measurements=len(counts),
            invocations=sum(counts) if counts else None,
            verified_outcomes=len(outcomes),
            successes=outcomes.count(True),
        )
    return report


@dataclass(frozen=True, kw_only=True)
class ControlledTrial(Trial):
    """Task identifies a frozen scenario and replicate.

    Conditions identify all fixed settings including host, model, tools,
    other skills and verifier. Zero invocations denotes the skill-free arm.
    """

    task: str
    conditions: str


@dataclass(frozen=True)
class Comparison:
    with_skill: Effectiveness
    without_skill: Effectiveness
    unmatched_runs: int
    success_rate_difference: float | None


def compare(
    trials: Iterable[ControlledTrial], *, skill_id: str, enabled: bool = False
) -> Comparison | None:
    """Return paired success rates' difference (with minus without) as a fraction.

    Only unique pairs with both independent outcomes contribute to either arm.
    """
    if not enabled:
        return None

    selected = [trial for trial in trials if trial.skill_id == skill_id]
    evaluate(selected, enabled=True)
    groups: dict[tuple[str, str], list[ControlledTrial]] = {}
    for trial in selected:
        if trial.task.strip() and trial.conditions.strip():
            groups.setdefault((trial.task, trial.conditions), []).append(trial)

    arms: dict[bool, list[Trial]] = {True: [], False: []}
    for runs in groups.values():
        if len(runs) != 2:
            continue
        pair = {
            run.invocations > 0: run
            for run in runs
            if run.invocations is not None and type(run.independently_verified) is bool
        }
        if len(pair) == 2:
            for invoked, run in pair.items():
                arms[invoked].append(run)

    empty = Effectiveness(0, 0, None, 0, 0)

    def summarize(records: list[Trial]) -> Effectiveness:
        return evaluate(records, enabled=True).get(skill_id, empty)

    treatment = summarize(arms[True])
    baseline = summarize(arms[False])
    pairs = treatment.eligible_tasks
    return Comparison(
        treatment,
        baseline,
        len(selected) - 2 * pairs,
        (treatment.successes - baseline.successes) / pairs if pairs else None,
    )
