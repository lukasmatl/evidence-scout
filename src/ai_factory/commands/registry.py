"""Command syntax and help ported from the Factory TypeScript registry."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Command:
    description: str
    allowed: tuple[str, ...] = ()
    required: tuple[str, ...] = ()
    scope: str = ""
    phase: str = "inspect"
    target: str = ""
    maintenance: bool = False
    help_required: tuple[str, ...] = ()
    compatibility_options: tuple[str, ...] = ()
    help_notes: tuple[str, ...] = ()


COMMANDS = {
    "setup": Command(
        "Initialize all four workspace tools with defaults",
        allowed=("tui", "all", "prd", "runner-draft", "dry-run"),
        help_notes=(
            "factory setup --all --dry-run --json --workspace ./project",
            "factory setup --all --workspace ./project --prd tasks/prd.json --runner-draft input.json",
            "Errors return 1. Runner drafts are workspace-relative.",
            "Rerun to fill missing files. A PRD alone leaves Runner needing configuration.",
        ),
    ),
    "architecture generate": Command(
        "Generate a validated architecture model and source map",
        allowed=("out",),
        help_notes=(
            "Defaults to the current directory and "
            ".evidence-scout/factory/architecture within the "
            "workspace.",
            "Output must be a new directory within the workspace. Relative output "
            "paths are workspace-relative.",
        ),
    ),
    "architecture diagnose": Command(
        "Report source-linked architecture findings",
        help_notes=(
            "Defaults to the current workspace. Uses Archify built-in TypeScript "
            "rules. Use architecture check for explicit dependency-cruiser rules.",
            "Exit 0: no error or warning findings. Exit 4: policy violations. Exit 2: "
            "unavailable tooling or invalid results.",
        ),
    ),
    "architecture render": Command(
        "Render a standalone HTML or SVG architecture diagram",
        allowed=("format", "input", "out"),
        required=("format",),
        help_notes=(
            "Use --format html or --format svg. Default input is "
            ".evidence-scout/factory/architecture/architecture.json.",
            "Default output is "
            ".evidence-scout/factory/architecture/architecture.html or "
            ".evidence-scout/factory/architecture/architecture.svg (light theme).",
            "Paths are workspace-relative or scoped absolute paths. Output must be a "
            "new file.",
        ),
    ),
    "architecture check": Command(
        "Check scoped dependencies against named forbidden rules using "
        "dependency-cruiser",
        allowed=("rules",),
        required=("rules",),
        help_notes=(
            "Use a workspace-relative or scoped absolute JSON policy. Defaults to the "
            "current workspace. Requires dependency-cruiser 18.9.1. Creates no files.",
            "Exit 0: clean or warning-only. Exit 4: error violations. Exit 2: invalid "
            "policy, unavailable tooling or invalid evidence.",
        ),
    ),
    "architecture dependencies": Command(
        "Export scoped dependency graph source using dependency-cruiser",
        allowed=("format", "out"),
        help_notes=(
            "Use --format mermaid|dot|d2|json (default mermaid). Defaults to the "
            "current workspace. Requires dependency-cruiser 18.9.1.",
            "Default output is "
            ".evidence-scout/factory/architecture/dependencies.mmd, .dot, .d2 or "
            ".json respectively.",
            "Output must be a new workspace-relative or scoped absolute file. --json "
            "prints command status.",
            "Exit 0: published. Exit 2: unavailable tooling, invalid scope or output, "
            "or publication failure.",
        ),
    ),
    "architecture diff": Command(
        "Compare two saved architecture models",
        allowed=("base", "head", "out"),
        required=("base", "head"),
        help_notes=(
            "Default output is "
            ".evidence-scout/factory/architecture/diff.html with a companion "
            "diff.receipt.json.",
            "Paths are workspace-relative or scoped absolute paths. Both output files "
            "must be new.",
        ),
    ),
    "archify require": Command(
        "Check the executable prerequisite for a requested Archify operation",
        allowed=("operation",),
        required=("operation",),
        scope="standalone",
    ),
    "dependency-cruiser require": Command(
        "Check the installed dependency-cruiser version",
        scope="standalone",
    ),
    "scout require": Command(
        "Check the executable prerequisite for a required Scout operation",
        allowed=("operation",),
        required=("operation",),
        scope="standalone",
    ),
    "assess": Command(
        "Inspect repository capabilities and gaps",
        allowed=("repo", "exclude"),
        phase="plan",
    ),
    "design plan": Command(
        "Preview Command Center options and file changes",
        allowed=("assessment", "mapping", "selection", "saved", "catalog"),
        required=("assessment", "mapping", "selection"),
    ),
    "init plan": Command(
        "Preview files for a new Command Center",
        allowed=(
            "template",
            "assessment",
            "mapping",
            "design",
            "behavior-sample",
        ),
        required=("mapping",),
        help_required=("assessment", "design"),
        compatibility_options=("template",),
        help_notes=(
            "Use a completed, reviewed design plan with its matching assessment and "
            "mapping.",
            "--template <id> is accepted in place of --assessment for compatibility "
            "and returns reviewed-design-required (exit 3).",
        ),
    ),
    "init approve": Command(
        "Review and approve an init plan interactively",
        allowed=("plan", "output", "assessment", "mapping", "design"),
        required=("plan", "output", "assessment", "mapping", "design"),
        scope="plan",
    ),
    "init apply": Command(
        "Publish a Command Center and archive direct inputs under init/",
        allowed=(
            "plan",
            "approval",
            "assessment",
            "mapping",
            "design",
            "behavior-sample",
        ),
        help_notes=(
            "Use --assessment, --mapping and --design together, or --plan with --approval.",
        ),
        scope="plan",
    ),
    "init recover": Command(
        "Resume interrupted publication",
        allowed=(
            "run-id",
            "plan",
            "approval",
            "assessment",
            "mapping",
            "design",
            "behavior-sample",
        ),
        required=("run-id",),
        help_notes=(
            "Use --assessment, --mapping and --design together, or --plan with --approval.",
        ),
        scope="plan",
    ),
    "equip explain": Command(
        "Explain a recommendation", target="skill", allowed=("goal", "agent")
    ),
    "equip status": Command("Inspect saved skill drift"),
    "equip reassess": Command("Review skill changes"),
    "equip resolve": Command(
        "Resolve dependencies and compatibility",
        allowed=(
            "save",
            "include",
            "reuse",
            "exclude",
            "defer",
            "profiles",
            "scope",
            "agent",
            "workspace-id",
        ),
    ),
    "equip select": Command(
        "Select skills",
        allowed=(
            "interactive",
            "include",
            "reuse",
            "exclude",
            "defer",
            "profiles",
            "scope",
            "agent",
            "workspace-id",
        ),
        help_notes=(
            "Repeat --include ID, --reuse ID, --exclude ID or --defer ID=CONDITION. "
            "Use --interactive for terminal review. Prints a proposal only.",
        ),
    ),
    "equip recommend": Command("Recommend skills", allowed=("goal", "agent")),
    "equip inspect": Command("Inspect project and global skills"),
    "equip catalog": Command("List bundled skills and metadata"),
    "equip evaluate": Command(
        "Evaluate project skills at Tier 1",
        allowed=("pack", "skill", "path", "tier", "refresh"),
        help_notes=("Defaults to all project skills. --skill matches an exact project ID. --path selects a directory relative to cwd or absolute. --refresh bypasses verified Tier 1 reuse.",
                "Use uv tool install --python 3.13 skillevaluator==1.5.0",
                "Add skillspector 2.13.7 and gitleaks 8.30.0 to PATH.",
                "Check coverage in --json. Pass/warn succeed, block/incomplete deny.",
                "Static checks cannot prove effectiveness or guarantee network isolation.",
                "Example: factory equip evaluate --workspace . --pack engineering",
        ),
    ),
    "equip report": Command(
        "Read or compare skill evaluation reports",
        allowed=("run-id", "compare"),
        help_notes=("Reads the latest finalized workspace run including failures, or --run-id ID for a specific run. Use --compare OLD_ID to compare assessed findings against that run. Missing coverage is unassessed.",),
    ),
    "equip install": Command(
        "Copy a skill pack or all packs to project or user agent skills",
        allowed=("pack", "scope", "dry-run", "evaluate"),
        required=("pack", "scope"),
        help_notes=(
            "Packs: factory, code_scout, commercial, engineering, product, specialists, "
            "verification, communication, founder, ralph, all.",
            "Ralph Beads conversion requires bd (Go) or br (Rust). JSON needs neither.",
            "Use --scope project --workspace PATH or --scope global. "
            "Preview with --dry-run.",
            "--evaluate requires project scope and writes fresh evaluation evidence even during --dry-run.",
            "Recheck evaluated files and modes before each rename.",
        ),
    ),
    "equip plan": Command(
        "Preview agents, skills and prerequisites",
        allowed=("profile", "from-selection"),
        help_required=("profile",),
        scope="center",
    ),
    "equip apply": Command(
        "Install approved skills",
        allowed=("plan", "approval"),
        required=("plan", "approval"),
        scope="center",
    ),
    "equip recover": Command(
        "Recover an interrupted installation",
        allowed=("run-id", "plan", "approval"),
        required=("run-id", "plan", "approval"),
        scope="center",
    ),
    "equip reverse": Command(
        "Reverse an approved installation",
        allowed=("run-id", "plan", "approval"),
        required=("run-id", "plan", "approval"),
        scope="center",
    ),
    "preflight": Command(
        "Validate synthetic entry, task readiness, provider qualifications or "
        "protected checks",
        allowed=(
            "entry",
            "graph",
            "ledger",
            "providers",
            "provider-policy",
            "provider-inventory",
            "protect",
            "check-policy",
            "check-proposal",
            "owner-review",
        ),
        scope="center",
    ),
    "freeze": Command(
        "Freeze an approved local fixture candidate",
        allowed=("task", "entry", "ledger", "check-policy", "approval"),
        required=("task",),
        scope="center",
        phase="freeze",
    ),
    "verify": Command(
        "Verify an approved frozen fixture candidate",
        allowed=("task", "approval", "owner-review", "reconcile"),
        required=("task",),
        scope="center",
        phase="verify",
    ),
    "batch reserve": Command(
        "Reserve capacity for an approved local fixture attempt",
        allowed=(
            "batch",
            "request",
            "evidence",
            "measurements",
            "trial-approval",
            "approval",
        ),
        scope="center",
    ),
    "batch assign": Command(
        "Persist the next eligible assignment for an approved fixture worker",
        allowed=(
            "batch",
            "request",
            "evidence",
            "measurements",
            "trial-approval",
            "approval",
        ),
        scope="center",
    ),
    "batch reconcile": Command(
        "Reconcile a persisted local fixture attempt",
        allowed=(
            "batch",
            "request",
            "evidence",
            "measurements",
            "trial-approval",
            "approval",
        ),
        scope="center",
    ),
    "batch control": Command(
        "Pause, cancel or recover a local fixture batch",
        allowed=(
            "batch",
            "request",
            "evidence",
            "measurements",
            "trial-approval",
            "approval",
        ),
        scope="center",
    ),
    "batch integrate": Command(
        "Recheck reviewed local fixture returns as one candidate",
        allowed=(
            "batch",
            "request",
            "evidence",
            "measurements",
            "trial-approval",
            "approval",
        ),
        scope="center",
    ),
    "batch compare": Command(
        "Evaluate matched local fixture batch reports",
        allowed=("comparison", "targets"),
        scope="standalone",
    ),
    "batch report": Command(
        "Summarize local fixture batch outcomes by project",
        allowed=("batch", "evidence", "measurements", "trial-approval"),
        scope="center",
    ),
    "batch status": Command(
        "Inspect local fixture queue, attempts and budgets",
        allowed=("batch", "evidence", "measurements", "trial-approval"),
        scope="center",
    ),
    "batch dispatch": Command(
        "Run the next eligible assignment in an isolated local fixture worker",
        allowed=(
            "batch",
            "request",
            "evidence",
            "measurements",
            "trial-approval",
            "approval",
        ),
        scope="center",
    ),
    "release capacity": Command(
        "Evaluate serial evidence for a local fixture trial",
        allowed=("evidence", "measurements", "approval"),
        scope="standalone",
    ),
    "release evidence": Command(
        "Summarize local Phase 2 fixture evidence and release holds",
        allowed=("evidence",),
        scope="standalone",
    ),
    "status": Command(
        "Inspect ownership, drift and incomplete operations",
        scope="center",
    ),
    "doctor": Command(
        "Validate a Command Center offline",
        allowed=("offline",),
        required=("offline",),
        scope="center",
    ),
    "update": Command(
        "Update a Command Center",
        allowed=("plan", "bundle", "apply", "approval", "resume"),
        scope="center",
        maintenance=True,
    ),
    "remove": Command(
        "Remove a managed component",
        allowed=("plan", "apply", "approval", "resume"),
        scope="center",
        target="skill",
        maintenance=True,
    ),
    "rollback": Command(
        "Restore a previous revision",
        allowed=("plan", "apply", "approval", "resume"),
        scope="center",
        target="run-id",
        maintenance=True,
    ),
}
