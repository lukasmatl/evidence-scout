import json

import pytest

from code_scout.engines import openai_compat
from scout_core.model_types import (
    OpenAIChatMessage,
    OpenAIChatRequest,
    OpenAICompatibilityError,
    OpenAIModelTarget,
)
from scout_core.transport import complete_chat


@pytest.mark.parametrize("output", [b"bad", b"[]", b"{}", None])
def test_recorded_failure(output, caplog, capsys):
    assert openai_compat.complete_chat is complete_chat
    target = OpenAIModelTarget(
        base_url="https://example.test/v1/",
        model="demo",
        timeout_seconds=12,
        max_tokens=800,
        parameters={},
    )
    request = OpenAIChatRequest(
        max_tokens=800,
        model="demo",
        messages=(OpenAIChatMessage(role="user", content="hi"),),
    )
    calls = []

    def record(http, timeout):
        calls.append((http, timeout))
        if output is None:
            raise OSError("offline")
        return output

    with pytest.raises(OpenAICompatibilityError) as caught:
        complete_chat(target, request, api_key="fixture-secret", transport=record)
    ((http, timeout),) = calls
    assert timeout == 12
    assert http.full_url == "https://example.test/v1/chat/completions"
    assert http.get_method() == "POST"
    assert http.get_header("Authorization") == "Bearer fixture-secret"
    assert http.get_header("Content-type") == "application/json"
    assert json.loads(http.data) == request.to_payload()
    assert "fixture-secret" not in str(caught.value) + caplog.text + str(
        capsys.readouterr()
    )
