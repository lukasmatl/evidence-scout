"""Compatibility imports for :mod:`ai_factory.skills.skill_tools`."""

import sys

from .skills.skill_tools import (
    assess_verification,
    encode,
    export_tickets,
    main,
    prerequisite,
    preview_tickets,
    require_input,
    validate_artifact,
)

__all__ = [
    "assess_verification",
    "encode",
    "export_tickets",
    "main",
    "prerequisite",
    "preview_tickets",
    "require_input",
    "validate_artifact",
]


if __name__ == "__main__":
    sys.exit(main())
