from __future__ import annotations

import json
from collections.abc import Callable
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from scout_core.model_types import (
    OpenAIChatRequest,
    OpenAIChatResponse,
    OpenAICompatibilityError,
    OpenAIModelTarget,
)

OpenAITransport = Callable[[Request, float], bytes]


def complete_chat(
    target: OpenAIModelTarget,
    request: OpenAIChatRequest,
    *,
    api_key: str | None,
    transport: OpenAITransport | None = None,
) -> OpenAIChatResponse:
    """Send the one HTTP payload shape used by all model-backed engines."""

    endpoint = _chat_completions_url(target.base_url)
    headers = {"Content-Type": "application/json"}
    if api_key is not None:
        headers["Authorization"] = f"Bearer {api_key}"
    http_request = Request(
        endpoint,
        data=json.dumps(request.to_payload()).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    send = _default_transport if transport is None else transport
    try:
        response_bytes = send(http_request, target.timeout_seconds)
        payload = json.loads(response_bytes)
        if not isinstance(payload, dict):
            raise TypeError("top-level response is not an object")
        return OpenAIChatResponse.from_payload(payload)
    except OpenAICompatibilityError:
        raise
    except Exception as error:
        raise OpenAICompatibilityError(
            f"OpenAI-compatible request to {endpoint} failed.",
            "Check the configured endpoint, model, credentials, and server logs.",
        ) from error


def _chat_completions_url(base_url: str) -> str:
    split = urlsplit(base_url)
    path = split.path.rstrip("/")
    if path.endswith("/chat/completions"):
        return base_url.rstrip("/")
    return f"{base_url.rstrip('/')}/chat/completions"


def _default_transport(request: Request, timeout: float) -> bytes:
    with urlopen(request, timeout=timeout) as response:  # noqa: S310
        return response.read()
