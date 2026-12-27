import json

import pytest

from code_scout.commands.cli import RootFallbackApp
from code_scout.runtime.config import load_global_config
from scout_core.config import ConfigError, list_profiles, resolve_profile


def test_profiles(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("CODE_SCOUT_HOME", str(tmp_path))
    path = tmp_path / "config.toml"
    base = """
[engines.fast.model]
model="quick"
base_url="http://localhost/v1"
[engines.verify.root_model]
model="root"
base_url="https://example.test/v1"
timeout_seconds=17
parameters={temperature=0.2}
api_key_env="ROOT_KEY"
[engines.verify.sub_model]
model="small"
base_url="https://example.test/v1"
api_key_env="SUB_KEY"
"""
    path.write_text(base + '[profiles.audit]\ntarget="verify.root_model"')
    env = {"CODE_SCOUT_HOME": str(tmp_path), "ROOT_KEY": "dummy"}
    selected = resolve_profile("audit", env)
    assert selected == resolve_profile("reasoning", env)
    assert (
        selected.target == load_global_config(require_secrets=False).verify.root_model
    )
    assert selected.target.timeout_seconds == 17
    assert selected.target.parameters == {"temperature": 0.2}
    with pytest.raises(ConfigError, match="SUB_KEY"):
        load_global_config(environment=env)
    with pytest.raises(ConfigError):
        resolve_profile("unknown", env)
    assert RootFallbackApp()(["config", "profiles", "--format", "json"]) == 0
    output = capsys.readouterr().out
    assert "ROOT_KEY" not in output
    rows = json.loads(output)["profiles"]
    assert rows == list_profiles(env)
    assert [row["name"] for row in rows] == ["audit", "fast", "reasoning", "sub"]
    assert rows[1]["locality"] == "local"
    assert RootFallbackApp()(["config", "profiles"]) == 0
    assert "verify.root_model" in capsys.readouterr().out
    for alias in (
        'fast]\ntarget="fast.model"',
        'a]\ntarget="fast"',
        "a]",
        'a]\ntarget="fast.model"\nsecret="x"',
    ):
        path.write_text(base + "[profiles." + alias)
        with pytest.raises(ConfigError):
            list_profiles(env)
