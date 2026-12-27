from __future__ import annotations

import ipaddress
import os
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from scout_core.errors import ConfigError
from scout_core.model_types import OpenAIModelTarget

CODE_SCOUT_HOME_ENVIRONMENT_VARIABLE = "CODE_SCOUT_HOME"
GLOBAL_CONFIG_FILENAME = "config.toml"
_TARGET_FIELDS = {
    "base_url",
    "model",
    "api_key_env",
    "timeout_seconds",
    "max_tokens",
    "parameters",
}
_ENVIRONMENT_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_SENSITIVE_PARAMETER_PARTS = ("api_key", "apikey", "authorization", "secret")


@dataclass(frozen=True)
class ResolvedModelTarget:
    target: OpenAIModelTarget
    api_key: str | None


def code_scout_home(environment: Mapping[str, str] | None = None) -> Path:
    env = os.environ if environment is None else environment
    override = env.get(CODE_SCOUT_HOME_ENVIRONMENT_VARIABLE)
    if override is not None:
        if not override.strip():
            raise ConfigError(
                "CODE_SCOUT_HOME is empty.",
                "Set it to a directory or remove it to use ~/.code-scout.",
            )
        return Path(override).expanduser()
    return Path.home() / ".code-scout"


def global_config_path(environment: Mapping[str, str] | None = None) -> Path:
    return code_scout_home(environment) / GLOBAL_CONFIG_FILENAME


def load_config_toml(path: Path) -> dict[str, Any]:
    try:
        config_bytes = path.read_bytes()
    except FileNotFoundError as error:
        raise ConfigError(
            f"Global code-scout config not found at {path}.",
            "Run `code-scout config init` to create it.",
        ) from error
    try:
        return tomllib.loads(config_bytes.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise ConfigError(
            f"Global code-scout config at {path} is not valid TOML.",
            f"Fix the TOML syntax: {error}.",
        ) from error


def resolve_model_target(
    target: OpenAIModelTarget,
    *,
    name: str,
    environment: Mapping[str, str] | None = None,
) -> ResolvedModelTarget:
    env = os.environ if environment is None else environment
    if target.api_key_env is None:
        return ResolvedModelTarget(target=target, api_key=None)
    api_key = env.get(target.api_key_env)
    if api_key is None or not api_key.strip():
        raise ConfigError(
            f"Model target '{name}' references missing secret environment variable "
            f"{target.api_key_env}.",
            f"Set {target.api_key_env} before using this model target.",
        )
    return ResolvedModelTarget(target=target, api_key=api_key)


def parse_model_target(value: object, path: Path, name: str) -> OpenAIModelTarget:
    raw = _mapping(value, path, name)
    unknown = set(raw) - _TARGET_FIELDS
    if unknown:
        _schema_error(path, f"unknown field in {name}: {sorted(unknown)[0]}")
    for required in ("base_url", "model"):
        if required not in raw:
            _schema_error(path, f"{name} is missing required field '{required}'")
    base_url = _text(raw["base_url"], path, f"{name}.base_url")
    model = _text(raw["model"], path, f"{name}.model")
    if base_url != base_url.strip():
        _schema_error(path, f"{name}.base_url must not have surrounding whitespace")
    if any(character.isspace() for character in model):
        _schema_error(path, f"{name}.model must not contain whitespace")
    _validate_url(base_url, path, name)
    api_key_env = raw.get("api_key_env")
    if api_key_env is not None:
        api_key_env = _text(api_key_env, path, f"{name}.api_key_env")
        if _ENVIRONMENT_NAME.fullmatch(api_key_env) is None:
            _schema_error(path, f"{name}.api_key_env is not a valid environment name")
    elif not _is_local_url(base_url):
        _schema_error(
            path,
            f"remote model target {name} must set api_key_env; "
            "only local endpoints may be unauthenticated",
        )
    parameters = raw.get("parameters", {})
    if not isinstance(parameters, dict):
        _schema_error(path, f"{name}.parameters must be a TOML table")
    _validate_parameters(parameters, path, name)
    try:
        return OpenAIModelTarget(
            base_url=base_url,
            model=model,
            api_key_env=api_key_env,
            timeout_seconds=_number(
                raw.get("timeout_seconds", 300.0), path, f"{name}.timeout_seconds"
            ),
            max_tokens=_integer(
                raw.get("max_tokens", 4096), path, f"{name}.max_tokens"
            ),
            parameters=parameters,
        )
    except ValueError as error:
        _schema_error(path, f"invalid {name}: {error}")


def _validate_url(base_url: str, path: Path, name: str) -> None:
    try:
        split = urlsplit(base_url)
        hostname = split.hostname
        port = split.port
    except ValueError:
        hostname = None
        port = None
        split = urlsplit("")
    if split.scheme not in {"http", "https"} or hostname is None:
        _schema_error(path, f"{name}.base_url must be an absolute http(s) URL")
    if port == 0:
        _schema_error(path, f"{name}.base_url must use a valid TCP port")
    if split.username is not None or split.password is not None:
        _schema_error(path, f"{name}.base_url must not contain credentials")
    if split.query or split.fragment:
        _schema_error(path, f"{name}.base_url must not contain a query or fragment")
    if split.path.rstrip("/") in {"/api/generate", "/api/chat"}:
        _schema_error(
            path,
            f"{name}.base_url must use Ollama's OpenAI-compatible root such as "
            "http://localhost:11434/v1, not the native Ollama API path",
        )


def _is_local_url(base_url: str) -> bool:
    hostname = urlsplit(base_url).hostname
    if hostname is None:
        return False
    if hostname.casefold() == "localhost":
        return True
    try:
        return ipaddress.ip_address(hostname).is_loopback
    except ValueError:
        return False


def _validate_parameters(value: Mapping[str, object], path: Path, name: str) -> None:
    _validate_parameter_mapping(value, path, f"{name}.parameters")


def _validate_parameter_mapping(
    value: Mapping[str, object],
    path: Path,
    prefix: str,
) -> None:
    for key, item in value.items():
        normalized = key.casefold().replace("-", "_")
        if any(part in normalized for part in _SENSITIVE_PARAMETER_PARTS):
            _schema_error(
                path,
                f"{prefix}.{key} may contain a secret; use api_key_env instead",
            )
        if not _is_toml_value(item):
            _schema_error(path, f"{prefix}.{key} has an unsupported value")
        if isinstance(item, dict):
            _validate_parameter_mapping(item, path, f"{prefix}.{key}")


def _is_toml_value(value: object) -> bool:
    if value is None or isinstance(value, (str, int, float, bool)):
        return True
    if isinstance(value, list):
        return all(_is_toml_value(item) for item in value)
    if isinstance(value, dict):
        return all(
            isinstance(key, str) and _is_toml_value(item) for key, item in value.items()
        )
    return False


def _mapping(value: object, path: Path, name: str) -> Mapping[str, Any]:
    if not isinstance(value, dict):
        _schema_error(path, f"{name} must be a TOML table")
    return value


def _text(value: object, path: Path, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        _schema_error(path, f"{name} must be non-empty text")
    return value


def _number(value: object, path: Path, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        _schema_error(path, f"{name} must be a number")
    return float(value)


def _integer(value: object, path: Path, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        _schema_error(path, f"{name} must be an integer")
    return value


def _schema_error(path: Path, message: str) -> None:
    raise ConfigError(
        f"Global code-scout config at {path} has an invalid schema.",
        message[:1].upper() + message[1:] + ".",
    )


def profile_registry(raw: Mapping[str, Any], path: Path) -> dict[str, str]:
    roles = {
        "fast": "fast.model",
        "reasoning": "verify.root_model",
        "sub": "verify.sub_model",
    }
    canonical = set(roles.values())
    for name, entry in _mapping(raw.get("profiles", {}), path, "profiles").items():
        fields = _mapping(entry, path, "profile")
        if not name.strip() or name in roles or set(fields) != {"target"}:
            _schema_error(path, "invalid or duplicate profile")
        target = fields["target"]
        if not isinstance(target, str) or target not in canonical:
            _schema_error(path, "invalid profile target")
        roles[name] = target
    return dict(sorted(roles.items()))


def profile_target(
    name: str, environment: Mapping[str, str] | None = None
) -> tuple[str, OpenAIModelTarget]:
    path = global_config_path(environment)
    raw = load_config_toml(path)
    role = profile_registry(raw, path).get(name)
    if role is None:
        _schema_error(path, "unknown profile")
    engine, field = role.split(".")
    engines = _mapping(raw.get("engines"), path, "engines")
    section = _mapping(engines.get(engine), path, engine)
    return role, parse_model_target(section.get(field), path, role)


def resolve_profile(
    name: str, environment: Mapping[str, str] | None = None
) -> ResolvedModelTarget:
    role, target = profile_target(name, environment)
    return resolve_model_target(target, name=role, environment=environment)


def list_profiles(environment: Mapping[str, str] | None = None) -> list[dict[str, str]]:
    path = global_config_path(environment)
    raw = load_config_toml(path)
    rows = []
    for name, role in profile_registry(raw, path).items():
        engine, field = role.split(".")
        engines = _mapping(raw.get("engines"), path, "engines")
        section = _mapping(engines.get(engine), path, engine)
        target = parse_model_target(section.get(field), path, role)
        rows.append(
            dict(
                name=name,
                role=role,
                model=target.model,
                locality="local" if _is_local_url(target.base_url) else "remote",
            )
        )
    return rows
