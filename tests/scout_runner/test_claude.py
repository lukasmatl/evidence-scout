import json

import pytest

from scout_runner.execution.supervisor import InvalidRecord, Observation
from scout_runner.providers import claude


@pytest.mark.parametrize(
    "fields,code,expected",
    [
        ({}, 0, Observation.COMPLETED),
        ({"is_error": True}, 0, Observation.FAILED),
        ({"subtype": "error_max_turns"}, 0, Observation.FAILED),
        ({"subtype": "error_max_budget_usd"}, 0, Observation.FAILED),
        ({"permission_denials": [{"tool_name": "Write"}]}, 0, Observation.FAILED),
        ({}, 1, Observation.FAILED),
    ],
)
def test_result(fields, code, expected):
    turn, started = claude.decode(
        claude.Turn(), '{"type":"system","subtype":"init","session_id":"abc"}'
    )
    assert started is Observation.STARTED
    assert turn.session == "abc"
    assert claude.classify(turn, 0) is Observation.FAILED
    result = {"type": "result", "subtype": "success", "total_cost_usd": 0.12, **fields}
    turn, _ = claude.decode(turn, json.dumps(result))
    assert claude.classify(turn, code) is expected
    assert turn.cost_usd == 0.12
    with pytest.raises(InvalidRecord):
        claude.decode(turn, json.dumps(result))


def test_print_stream():
    assert claude.command() == (
        "claude",
        "-p",
        "--output-format",
        "stream-json",
        "--verbose",
    )
    turn, _ = claude.decode(claude.Turn(), '{"type":"assistant","session_id":"a"}')
    with pytest.raises(InvalidRecord):
        claude.decode(turn, '{"type":"result","session_id":"b"}')
    turn, _ = claude.decode(turn, '{"type":"result","subtype":"success"}')
    assert turn.cost_usd is None
