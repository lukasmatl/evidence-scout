"""Public entry point for shared Scout configuration and transport."""

from .errors import ConfigError, ScoutError
from .model_types import OpenAIModelTarget

__all__ = ["ConfigError", "OpenAIModelTarget", "ScoutError"]
