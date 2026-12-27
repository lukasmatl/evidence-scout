from __future__ import annotations

from scout_core.errors import ConfigError as ConfigError
from scout_core.errors import ScoutError as CodeScoutError


class CommandUsageError(CodeScoutError):
    """A command invocation contains invalid user-supplied arguments."""


class StorageError(CodeScoutError):
    """Local code-scout storage could not be read or written."""


class ExtractionError(CodeScoutError):
    """Workspace signal extraction failed in an expected way."""


class ExportError(CodeScoutError):
    """Architecture memory could not be exported."""


class GitChangeError(CodeScoutError):
    """A requested read-only Git comparison could not be collected."""
