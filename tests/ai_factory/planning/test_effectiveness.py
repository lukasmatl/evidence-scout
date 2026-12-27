from ai_factory.effectiveness import Effectiveness, Trial, evaluate


def test_disabled_skips_source():
    def source():
        raise AssertionError("accessed trial evidence")
        yield

    assert evaluate(source()) == {}


def test_missing_measurements_and_zero():
    tasks = [Trial("a"), Trial("b", 0, False), Trial("b", 2, True), Trial("b")]
    assert evaluate(tasks, enabled=True) == {
        "a": Effectiveness(1, 0, None, 0, 0),
        "b": Effectiveness(3, 2, 2, 2, 1),
    }


def test_controlled_pairs():
    from ai_factory.effectiveness import ControlledTrial, compare

    def run(count, result, task="a", conditions="fixed"):
        return ControlledTrial("s", count, result, task=task, conditions=conditions)

    first = run(2, True)
    base = run(0, False)
    assert compare([first, base], skill_id="s") is None
    for other in [
        run(0, False, "b"),
        run(0, False, conditions="changed"),
        run(None, False),
        run(0, None),
        first,
    ]:
        unmatched = compare([first, other], skill_id="s", enabled=True)
        assert unmatched.success_rate_difference is None

    runs = [first, base, run(0, True, "b"), run(1, True, "b"), run(1, False, "c")]
    report = compare(runs, skill_id="s", enabled=True)
    assert report.with_skill.eligible_tasks == report.without_skill.eligible_tasks == 2
    assert report.unmatched_runs == 1
    assert report.success_rate_difference == 0.5
