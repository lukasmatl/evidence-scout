from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ScoutError(Exception):
    """Base class for expected Scout failures shown by the CLI."""

    message: str
    hint: str | None = None

    def __post_init__(self) -> None:
        super().__init__(self.message)


class ConfigError(ScoutError):
    """Configuration or workspace setup is invalid."""
