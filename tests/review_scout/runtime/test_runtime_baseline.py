"""Offline compatibility contract for the pre-extraction engine imports."""

import json
from pathlib import Path
from urllib.request import Request

import pytest

from code_scout.commands.cli import RootFallbackApp
from code_scout.core.errors import ConfigError
from code_scout.engines.openai_compat import (
    OpenAIChatMessage,
    OpenAIChatRequest,
    OpenAICompatibilityError,
    complete_chat,
)
from code_scout.runtime.config import (
    global_config_path,
    load_global_config,
    resolve_model_target,
)


def test_runtime(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    monkeypatch.setenv("HOME", str(tmp_path))
    assert global_config_path({}) == tmp_path / ".evidence-scout/code-scout/config.toml"
    monkeypatch.setenv("CODE_SCOUT_HOME", str(tmp_path / "portable"))
    monkeypatch.delenv("RV_FAST_KEY", raising=False)
    path = global_config_path()
    assert path == tmp_path / "portable/config.toml"
    app = RootFallbackApp()
    assert app(["config", "init"]) == 0
    assert path.is_file()
    fixture = """
[engines.fast.model]
model = "quick"
base_url = "https://example.test/v1"
api_key_env = "RV_FAST_KEY"
parameters = { temperature = 0.3 }

[engines.verify.root_model]
model = "root"
base_url = "http://localhost/v1"

[engines.verify.sub_model]
model = "sub"
base_url = "http://localhost/v1"
"""
    path.write_text(fixture)
    config = load_global_config(require_secrets=False)
    fast = config.fast.model
    with pytest.raises(ConfigError, match="RV_FAST_KEY"):
        resolve_model_target(fast, name="fast.model")
    for role in ("root_model", "sub_model"):
        target = getattr(config.verify, role)
        assert target.model == role.split("_")[0]
        assert resolve_model_target(target, name=f"verify.{role}").api_key is None
    monkeypatch.setenv("RV_FAST_KEY", "dummy-value")
    assert app(["config", "show"]) == 0
    output = capsys.readouterr().out
    assert "quick" in output and "dummy-value" not in output
    assert app(["config", "validate"]) == 0
    key = resolve_model_target(fast, name="fast.model").api_key
    request = OpenAIChatRequest.from_target(fast, (OpenAIChatMessage("user", "hello"),))

    def transport(http: Request, timeout: float) -> bytes:
        assert http.full_url == "https://example.test/v1/chat/completions"
        assert timeout == fast.timeout_seconds
        assert http.get_header("Authorization") == "Bearer dummy-value"
        payload = json.loads(http.data or b"{}")
        assert payload["model"] == "quick"
        assert payload["messages"] == [{"role": "user", "content": "hello"}]
        assert payload["temperature"] == 0.3
        return b"{}"

    with pytest.raises(OpenAICompatibilityError):
        complete_chat(fast, request, api_key=key, transport=transport)
    path.write_text(fixture.replace("temperature = 0.3", 'model = "override"'))
    with pytest.raises(ConfigError):
        load_global_config()
