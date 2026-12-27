import pytest
from scout_core.model_types import (
    OpenAIChatMessage,
    OpenAIChatRequest,
    OpenAIChatResponse,
    OpenAICompatibilityError,
    OpenAIModelTarget,
)

from code_scout.core.errors import CodeScoutError
from code_scout.engines import contracts, openai_compat


def test_target_and_request():
    assert contracts.OpenAIModelTarget is OpenAIModelTarget
    assert openai_compat.OpenAIChatRequest is OpenAIChatRequest
    params = {"temperature": 0}
    target = OpenAIModelTarget("local", "m", parameters=params)
    params.clear()
    assert target.api_key_env is None
    assert target.timeout_seconds == 300
    request = OpenAIChatRequest.from_target(target, [OpenAIChatMessage("user", "hi")])
    for mapping in (target.parameters, request.parameters):
        with pytest.raises(TypeError):
            mapping["temperature"] = 1  # type: ignore[index]
    assert request.to_payload() == {
        "model": "m", "max_tokens": 4096, "temperature": 0,
        "messages": [{"role": "user", "content": "hi"}],
    }
    with pytest.raises(ValueError):
        OpenAIModelTarget("local", "m", parameters={"model": "other"})


def test_legacy_error():
    with pytest.raises(CodeScoutError) as caught:
        OpenAIChatResponse.from_payload({"choices": 1})
    assert type(caught.value) is OpenAICompatibilityError
    assert openai_compat.OpenAICompatibilityError is OpenAICompatibilityError
