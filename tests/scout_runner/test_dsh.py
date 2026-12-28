import json

import pytest

from scout_runner.execution.supervisor import InvalidRecord, Observation
from scout_runner.providers import dsh


@pytest.mark.parametrize(
    "reason,code,success",
    [
        ("completed", 0, True),
        ("completed", 1, False),
        ("failed", 0, False),
    ],
)
def test_headless_turn(reason, code, success):
    assert dsh.command() == ("dsh", "--profile", "headless", "--json")
    assert dsh.INPUT == "stdin"
    turn, started = dsh.decode(dsh.Turn(), '{"type":"session","sessionId":"a"}')
    assert started is Observation.STARTED
    assert dsh.decode(turn, '{"type":"thinking","text":"private"}') == (turn, None)
    turn, _ = dsh.decode(turn, '{"type":"tool","status":"completed"}')
    assert dsh.classify(turn, 0) is Observation.FAILED
    final = {"type": "final", "sessionId": "b", "reason": {"kind": reason}}
    with pytest.raises(InvalidRecord):
        dsh.decode(turn, json.dumps(final))
    final["sessionId"] = "a"
    turn, _ = dsh.decode(turn, json.dumps(final))
    assert dsh.classify(turn, code) is (
        Observation.COMPLETED if success else Observation.FAILED
    )


def test_error_without_final():
    turn, event = dsh.decode(dsh.Turn(), '{"type":"error"}')
    assert event is Observation.FAILED
    assert dsh.classify(turn, 0) is Observation.FAILED
