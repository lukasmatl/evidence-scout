import pytest

from scout_runner.execution.supervisor import Observation
from scout_runner.providers import codex


@pytest.mark.parametrize(
    ("terminal", "code", "expected"),
    [
        ("turn.completed", 0, Observation.COMPLETED),
        ("turn.completed", 1, Observation.FAILED),
        ("turn.failed", 0, Observation.FAILED),
        ("error", 0, Observation.FAILED),
        (None, 0, Observation.FAILED),
    ],
)
def test_turn(terminal, code, expected):
    assert codex.command() == (
        "codex",
        "exec",
        "--json",
        "--sandbox",
        "workspace-write",
        "-",
    )
    turn, _ = codex.decode(codex.Turn(), '{"type":"thread.started","thread_id":"abc"}')
    turn, _ = codex.decode(turn, '{"type":"item.completed","item":{"id":"a"}}')
    if terminal:
        turn, _ = codex.decode(
            turn, f'{{"type":"{terminal}","usage":{{"input_tokens":7}}}}'
        )
        assert turn.usage == {"input_tokens": 7}
    assert turn.session == "abc" and turn.items == 1
    assert codex.classify(turn, code) is expected
    assert codex.COST_USD is None
