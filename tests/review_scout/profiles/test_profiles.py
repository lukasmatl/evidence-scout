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


def test_folder_commands(tmp_path, monkeypatch):
    from code_scout.commands.cli import ScoutUsageError, _parse_scout_invocation
    from review_scout.commands.cli import parse

    monkeypatch.setenv("CODE_SCOUT_HOME", str(tmp_path))
    monkeypatch.setenv("REVIEW_SCOUT_HOME", str(tmp_path / "review"))
    (tmp_path / "config.toml").write_text(
        '[engines.fast.model]\nmodel="quick"\nbase_url="http://localhost/v1"\n'
        '[engines.verify.root_model]\nmodel="deep"\nbase_url="http://localhost/v1"'
    )
    for root, name, other in (("a", "fast", "reasoning"), ("b", "reasoning", "fast")):
        workspace = tmp_path / root
        common = ["--workspace", str(workspace)]
        for tool in ("code-scout", "review-scout"):
            path = workspace / ".evidence-scout" / tool / "config.toml"
            path.parent.mkdir(parents=True)
            path.write_text(f'profile="{name}"')
            if tool == "code-scout":

                def code(*extra, common=common):
                    return _parse_scout_invocation(
                        ["-q", "test", *common, *extra]
                    ).profile

                assert code() == name
                assert code("--model-profile", other) == other
                invalid = ScoutUsageError
                command = code
            else:

                def review(*extra, common=common):
                    return parse(
                        ["review", "--staged", "--llm", *common, *extra]
                    ).profile

                context = ["context", "--staged", "--bundle", "a" * 64, *common]
                assert review() == [name]
                assert review("--profile", other) == [other]
                assert parse(context).max_characters == 16000
                path.write_text("max_characters=800")
                assert parse(context).max_characters == 800
                assert (
                    parse(context + ["--max-characters", "900"]).max_characters == 900
                )
                invalid = SystemExit
                command = review
            for bad in ('profile="unknown"', 'api_key_env="X"', 'base_url="evil"'):
                path.write_text(bad)
                with pytest.raises(invalid):
                    command()
            path.unlink()
            assert command() == ("" if tool == "code-scout" else ["reasoning"])
