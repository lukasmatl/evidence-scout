"""Lazy, explicit exports for the documented pre-package module paths."""

import sys
from importlib import import_module
from importlib.abc import Loader, MetaPathFinder
from importlib.util import spec_from_loader

# Preserve the original export surface, including historically exported private
# helpers. Only resolve a canonical implementation when its legacy path is used.
_EXPORTS = {
    "ai_factory.assessment": (
        "ai_factory.planning.assessment",
        (
            "Inspection",
            "LIMIT",
            "PATTERNS",
            "ROOT_SIGNALS",
            "assess",
            "finding",
            "reject_constant",
            "scout_status",
        ),
    ),
    "ai_factory.cli": (
        "ai_factory.commands.cli",
        (
            "DuplicateKey",
            "design_inputs",
            "dispatch",
            "main",
            "reject_constant",
            "unique_object",
        ),
    ),
    "ai_factory.design": (
        "ai_factory.planning.design",
        (
            "ACTIONS",
            "VERIFICATION",
            "anchors",
            "delta",
            "document",
            "indexed",
            "logical",
            "normalize",
            "plan_design",
            "preview",
            "recommendations",
            "reference",
            "reject",
            "render",
            "resolve",
            "version",
        ),
    ),
    "ai_factory.design_catalog": (
        "ai_factory.planning.design_catalog",
        (
            "BUNDLE",
            "CATALOG",
            "GROUPS",
            "PRESETS",
            "SKILL",
            "catalog",
        ),
    ),
    "ai_factory.diagnostics": (
        "ai_factory.utils.diagnostics",
        (
            "EXIT_STATUS",
            "command_result",
            "diagnostic",
        ),
    ),
    "ai_factory.equip_discovery": (
        "ai_factory.equip.equip_discovery",
        (
            "discover_skills",
        ),
    ),
    "ai_factory.equip_plan": (
        "ai_factory.equip.equip_plan",
        (
            "CATALOG",
            "LICENSE",
            "NOTICE",
            "TIERS",
            "catalog",
            "closure",
            "collisions",
            "document",
            "id_list",
            "local_document",
            "pinned_profile",
            "plan_equip",
            "render",
            "require_committed_center",
            "selected_skill",
            "tools_for",
        ),
    ),
    "ai_factory.equip_publication": (
        "ai_factory.equip.equip_publication",
        (
            "equip_publication",
        ),
    ),
    "ai_factory.equip_reverse": (
        "ai_factory.equip.equip_reverse",
        (
            "_verify_tree",
            "reverse_setup",
        ),
    ),
    "ai_factory.init_plan": (
        "ai_factory.initialization.init_plan",
        (
            "FOUNDATION_LOCK",
            "SECTIONS",
            "file_record",
            "knowledge",
            "plan_init",
            "render",
            "validate_delivery",
            "validate_ofs",
            "write_manifest",
        ),
    ),
    "ai_factory.init_publication": (
        "ai_factory.initialization.init_publication",
        (
            "init_publication",
        ),
    ),
    "ai_factory.inspection": (
        "ai_factory.lifecycle.inspection",
        (
            "CORE",
            "ERRORS",
            "Inspection",
            "SHA",
            "UUID",
            "document",
            "inspect_drift",
            "inspect_inputs",
            "inspect_journal",
            "inspect_ownership",
            "inspect_status",
            "inspect_verification",
            "private_document",
            "read_local",
            "validate_intent",
        ),
    ),
    "ai_factory.maintenance": (
        "ai_factory.lifecycle.maintenance",
        (
            "HELD",
            "PREFIX",
            "apply",
            "authorize",
            "binding",
            "candidate",
            "equip_ownership",
            "history",
            "live",
            "operation_base",
            "original_run",
            "publish",
            "removal",
            "revalidate",
            "reversal",
            "state",
            "update",
            "validate_removal",
        ),
    ),
    "ai_factory.options": (
        "ai_factory.commands.options",
        (
            "COMMANDS",
            "GLOBAL",
            "OPTIONS",
            "REPEATABLE",
            "SWITCHES",
            "Invocation",
            "accepts",
            "command_help",
            "parse_invocation",
            "tokenize",
        ),
    ),
    "ai_factory.registry": (
        "ai_factory.commands.registry",
        (
            "COMMANDS",
            "Command",
        ),
    ),
    "ai_factory.scaffold_files": (
        "ai_factory.initialization.scaffold_files",
        (
            "ScaffoldFiles",
        ),
    ),
    "ai_factory.scope": (
        "ai_factory.utils.scope",
        (
            "Boundaries",
            "Directory",
            "RepositoryRoot",
            "ScopeError",
            "_changed",
            "_marker",
            "_name",
            "_same",
            "digest",
            "identity",
            "path_binding",
            "pruned",
            "relative",
            "roots",
            "under",
            "validate_destination",
        ),
    ),
    "ai_factory.serialization": (
        "ai_factory.utils.serialization",
        (
            "canonical",
            "encode",
            "parse_json",
        ),
    ),
    "ai_factory.setup_transaction": (
        "ai_factory.lifecycle.setup_transaction",
        (
            "LIMIT",
            "_image",
            "_matches",
            "_mkdir",
            "_private_ledger",
            "_publish",
            "_receipt",
            "_record",
            "_verify",
            "authorize_init",
            "check_expiry",
            "publish_init",
            "publish_setup",
            "reject",
        ),
    ),
    "ai_factory.skill_artifacts": (
        "ai_factory.skills.skill_artifacts",
        (
            "ARTIFACT_SCHEMA",
            "AssetError",
            "artifact_digest",
            "artifact_validator",
            "keyed",
            "parse_json",
            "read_bytes",
            "require_input",
            "schema_diagnostic",
            "sha256",
            "validate_acceptance",
            "validate_artifact",
            "validate_content",
            "validate_history",
            "validate_report",
            "verify_assets",
        ),
    ),
    "ai_factory.skill_input": (
        "ai_factory.skills.skill_input",
        (
            "Boundaries",
            "keyed",
            "read_bytes",
            "require_input",
            "sha256",
        ),
    ),
    "ai_factory.skill_policy": (
        "ai_factory.skills.skill_policy",
        (
            "nonempty",
            "pinned_policy_steps",
            "policy_steps",
            "require_input",
            "sha256",
            "strings",
        ),
    ),
    "ai_factory.skill_tickets": (
        "ai_factory.skills.skill_tickets",
        (
            "Boundaries",
            "artifact_validator",
            "criterion_entries",
            "criterion_text",
            "encode",
            "export_tickets",
            "identity",
            "keyed",
            "nonempty",
            "object_row",
            "parse_json",
            "preview_tickets",
            "read_bytes",
            "relative",
            "require_input",
            "rows",
            "sha256",
            "strings",
            "validate_history",
        ),
    ),
    "ai_factory.skill_verify": (
        "ai_factory.skills.skill_verify",
        (
            "Boundaries",
            "ScoutRequired",
            "approved_criteria",
            "assess_verification",
            "capture_local",
            "criterion_entries",
            "criterion_text",
            "decode",
            "encode",
            "executable",
            "is_digest",
            "keyed",
            "local_rule",
            "native_assess",
            "nonempty",
            "object_row",
            "parse_json",
            "pinned_policy_steps",
            "prerequisite",
            "read_bytes",
            "relative",
            "require_input",
            "require_scout",
            "review_observations",
            "rows",
            "run_tool",
            "scoped_read",
            "scout_read",
            "sha256",
            "strings",
        ),
    ),
    "ai_factory.tool_prerequisites": (
        "ai_factory.skills.tool_prerequisites",
        (
            "DEPENDENCY_CRUISER_VERSION",
            "OUTPUT_LIMIT",
            "diagnostic",
            "executable",
            "prerequisite",
            "run_tool",
        ),
    ),
}


class _LegacyImports(MetaPathFinder, Loader):
    """Resolve only the explicit legacy names without importing their owners early."""

    def find_spec(self, fullname, path=None, target=None):
        if fullname in _EXPORTS:
            return spec_from_loader(fullname, self)
        return None

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        owner, exports = _EXPORTS[module.__name__]
        implementation = import_module(owner)
        module.__all__ = list(exports)
        for symbol in exports:
            setattr(module, symbol, getattr(implementation, symbol))


def install():
    """Register legacy import resolution once, including after package reload."""
    if not any(isinstance(finder, _LegacyImports) for finder in sys.meta_path):
        sys.meta_path.append(_LegacyImports())
