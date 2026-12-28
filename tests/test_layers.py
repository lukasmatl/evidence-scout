import pytest

from scout_core.config import ConfigError, resolve_config


def test_layers(tmp_path, monkeypatch):
    monkeypatch.setenv("CODE_SCOUT_HOME", str(tmp_path))
    defaults = {
        "engines": {"fast": {"max_turns": 8}},
        "path": tmp_path,
        "enabled": True,
        "items": ["a"],
    }

    def read(root, **kwargs):
        return resolve_config("code-scout", defaults, workspace=root, **kwargs)

    a, b = tmp_path / "a", tmp_path / "b"
    local = a / ".evidence-scout/code-scout/config.toml"
    assert read(a).values == defaults
    assert not a.exists()
    local.parent.mkdir(parents=True)
    local.write_text("engines.fast.max_turns=0")
    assert read(a).values["engines"]["fast"]["max_turns"] == 0
    global_path = tmp_path / "config.toml"
    global_path.write_text(
        'enabled=false\nitems=[]\npath="x"\nengines.fast.max_turns=2'
    )
    assert read(b).values["engines"]["fast"]["max_turns"] == 2
    result = read(a)
    assert result.values == dict(
        defaults,
        enabled=False,
        items=[],
        path=tmp_path / "x",
        engines={"fast": {"max_turns": 0}},
    )
    assert result.provenance["engines.fast.max_turns"] == str(local)
    extra = b / "extra.toml"
    extra.parent.mkdir()
    extra.write_text("engines.fast.max_turns=3")
    monkeypatch.setenv("TURNS", "4")
    options = dict(explicit=extra, env_keys={"engines.fast.max_turns": "TURNS"})
    assert read(a, explicit=extra).values["engines"]["fast"]["max_turns"] == 3
    assert read(a, **options).values["engines"]["fast"]["max_turns"] == 4
    assert (
        read(a, **options, flags={"engines": {"fast": {"max_turns": 5}}}).values[
            "engines"
        ]["fast"]["max_turns"]
        == 5
    )
    local.unlink()
    assert read(a).values == read(b).values
    for key in ("enabled", "unknown", "engines.fast.max_turns"):
        local.write_text(f'{key}="hidden"')
        with pytest.raises(ConfigError) as exc:
            read(a)
        assert (
            key in str(exc.value)
            and str(local) in str(exc.value)
            and "hidden" not in str(exc.value)
        )
    local.write_text("[")
    with pytest.raises(ConfigError):
        read(a)
    local.unlink()
    local.symlink_to(global_path)
    with pytest.raises(ConfigError):
        read(a)


def test_protected_empty_table(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    config = tmp_path / ".evidence-scout/code-scout/config.toml"
    config.parent.mkdir(parents=True)
    config.write_text("[credentials]")
    with pytest.raises(ConfigError, match="credentials"):
        resolve_config(
            "code-scout", {"credentials": {}},
            environment={"CODE_SCOUT_HOME": str(tmp_path)}
        )


def test_tool_settings(tmp_path):
    for tool, key, default, override in (
        ("factory", "exclude", ["vendor"], []),
        ("review-scout", "timeout_seconds", 3600, 12),
    ):
        path = tmp_path / ".evidence-scout" / tool / "config.toml"
        path.parent.mkdir(parents=True)
        path.write_text(f"{key}={override}")
        env = {tool.upper().replace("-", "_") + "_HOME": str(tmp_path)}
        result = resolve_config(
            tool, {key: default}, workspace=tmp_path, environment=env
        )
        assert result.values[key] == override
        assert result.provenance[key] == str(path)
