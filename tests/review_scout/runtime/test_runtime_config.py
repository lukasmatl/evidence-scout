import pytest

from code_scout.core.errors import ConfigError
from code_scout.runtime import config as legacy
from scout_core import config


def test_selected(tmp_path):
    env = {"CODE_SCOUT_HOME": str(tmp_path)}
    with pytest.raises(ConfigError, match="not found"):
        legacy.load_global_config(environment=env)
    path = legacy.create_global_config(environment=env)
    assert path == config.global_config_path(env)
    original = path.read_text()
    path.write_text("[")
    with pytest.raises(ConfigError, match="valid TOML"):
        legacy.load_global_config(environment=env)
    path.write_text(original.replace("http:", "ftp:"))
    with pytest.raises(ConfigError, match="invalid schema"):
        legacy.load_global_config(environment=env)
    path.write_text(
        original.replace("timeout_seconds = 300", 'api_key_env = "TEST_KEY"', 1)
    )
    models = legacy.load_global_config(environment=env, require_secrets=False)
    with pytest.raises(ConfigError, match="Unknown"):
        models.target("missing")
    target = models.target("fast")
    with pytest.raises(ConfigError, match="TEST_KEY"):
        legacy.resolve_model_target(target, name="fast", environment=env)
    assert (
        config.resolve_model_target(
            target, name="fast", environment={"TEST_KEY": "fake"}
        ).api_key
        == "fake"
    )
