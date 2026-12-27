from unittest.mock import Mock
from urllib.error import HTTPError

import pytest

from review_scout import consent
from scout_core.config import ConfigError
from scout_core.model_types import (
    OpenAIChatMessage,
    OpenAIChatRequest,
    OpenAICompatibilityError,
)


def configure(tmp_path, url):
    (tmp_path / "config.toml").write_text(f"""[engines.verify.root_model]
model="demo"
base_url="{url}"
api_key_env="TEST_KEY"
[profiles.audit]
target="verify.root_model"
""")
    return {"CODE_SCOUT_HOME": str(tmp_path), "TEST_KEY": "fake"}


@pytest.mark.parametrize("host", ["localhost", "127.0.0.2", "[::1]"])
def test_local(tmp_path, host):
    env = configure(tmp_path, f"http://{host}:8080/v1")
    assert consent.select(llm=1, environment=env).api_key == "fake"
    assert consent.select(profiles=["audit"], environment=env) == consent.select(
        llm=1, profiles=["audit"], environment=env
    )


def test_disabled(monkeypatch):
    monkeypatch.setattr(consent, "profile_target", Mock(side_effect=AssertionError))
    assert consent.investigate(None) is None
    for options in [
        dict(llm=2),
        dict(profiles=[" "]),
        dict(profiles=["a", "a"]),
        dict(allow_remote=2),
    ]:
        with pytest.raises(ValueError):
            consent.select(**options)


@pytest.mark.parametrize(
    "url,allow",
    [
        ("https://localhost.example", 0),
        ("https://example.test", 0),
        ("http://example.test", 1),
        ("https://localhost@evil.test", 1),
        ("http://localhost:", 1),
        ("http://localhost/%20?", 1),
    ],
)
def test_denied(tmp_path, monkeypatch, url, allow):
    for name in ["resolve_model_target", "complete_chat"]:
        monkeypatch.setattr(consent, name, Mock(side_effect=AssertionError))
    with pytest.raises((ConfigError, ValueError)):
        consent.investigate(
            None, llm=1, allow_remote=allow, environment=configure(tmp_path, url)
        )


def test_remote(tmp_path, monkeypatch):
    env = configure(tmp_path, "https://example.test")
    build = Mock()
    monkeypatch.setattr(consent, "build_opener", build)
    send = build.return_value.open
    send.side_effect = HTTPError("https://example.test", 302, "redirect", {}, None)
    request = OpenAIChatRequest(
        model="demo",
        messages=(OpenAIChatMessage(role="user", content="test"),),
        max_tokens=10,
    )
    with pytest.raises(OpenAICompatibilityError):
        consent.investigate(request, llm=1, allow_remote=1, environment=env)
    send.assert_called_once()
    proxy, redirect = build.call_args.args
    assert proxy.proxies == {}
    assert redirect.redirect_request() is None
    del env["TEST_KEY"]
    with pytest.raises(ConfigError):
        consent.investigate(request, llm=1, allow_remote=1, environment=env)
    send.assert_called_once()
