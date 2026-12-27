# Package ownership

`code_scout` is an empty package boundary. Its only Python file is
`__init__.py`; every implementation belongs to one of the owning subpackages
below.

| Package | Owns |
| --- | --- |
| `code_scout.core` | Cross-cutting primitives, including the shared error taxonomy. |
| `code_scout.workspace` | Workspace-local paths, configuration, and status. |
| `code_scout.runtime` | User-level runtime configuration and model routing. |
| `code_scout.commands` | CLI adaptation, command specifications, parsing, dispatch, and diagnostics. |
| `code_scout.engines` | Query-engine contracts, registry, providers, and engine implementations. |
| `code_scout.evidence` | Evidence assessment, packs, retrieval, navigation, and evidence tools. |
| `code_scout.impact` | Git change selection, change mapping, traversal, and reports. |
| `code_scout.extractors` | Source and metadata extractors plus their catalog and profiles. |
| `code_scout.harvest` | Raw-evidence collection, adapters, assembly, facts, and revisions. |
| `code_scout.models` | Typed graph, fact, workspace, and quality models. |
| `code_scout.pipeline` | Scan, watch, snapshot, inspection, and incremental orchestration. |
| `code_scout.storage` | Database schema, persistence, snapshots, and stored evidence. |
| `code_scout.utils` | Small shared utility functions that do not own a feature workflow. |
| `code_scout.domain` | Domain normalization and graph resolution. |
| `code_scout.verification` | Frozen-profile policies, checkpoints, sessions, execution, integrity, and receipts. |

## Contributor rule

First-party imports must name the owning subpackage directly. For example,
import workspace configuration from `code_scout.workspace.config`, rather than
from `code_scout.config`.

Do not add Python modules directly under `src/code_scout`, including
root-level compatibility or forwarding modules. Compatibility modules are not
permitted: callers must migrate to the owning subpackage. The root-package
guard in `tests/code_scout/test_root_package.py` protects this rule.

The root-package guard in `tests/code_scout/test_root_package.py` is a permanent
regression check: it must pass with `__init__.py` as the sole Python file in
the root package.

## Scout skill ownership and routing

Choose by requested output. For an approved Factory story, use the catalog
workflow that owns its artifacts and approvals. For a local question within
that story, use the standalone route below. A supplied bundle takes precedence
over fresh discovery when the request asks what it proves. A request for the
next probe takes precedence over a readiness assessment. Reserve general
discovery for questions left after these choices.

Each suffix expands to the canonical `src/ai_factory/assets/skills/code_scout/code-scout-<suffix>/SKILL.md`.
R means REFERENCE.md, A means agents/openai.yaml (including its self-invocation),
and T means REPORT-TEMPLATE.md. Incoming names use the same suffix convention.
README links the five rows marked README. The evidence note
[on overlapping workflows](evidence/no-new-preflight-evaluate-evidence-recommend-collection-skills.md)
also names the investigation workflows. The code_scout pack registers all ten workflows.
The last column names related entries in `src/ai_factory/assets/skills/catalog.json`
or identifies a gap.

| Suffix | Decision and bundle | Incoming consumers | Matching prompt and operation | Factory counterpart |
|---|---|---|---|---|
| cli | Rewrite broad impact trigger to cover prospective changes | README, health audit, preflight, evaluate-evidence, recommend-collection, evidence-question-docs | “Trace checkout” → static search and source. “Would removing this API break callers?” → trace callers before a diff exists. “Check this behavior with a model” → verify | factory-research, factory-diagnose |
| text-search | Keep R A | README, cli and its R, impact-review | “Find KEY across packages repeatedly” → tgrep with rg fallback. “Find KEY once in config” → direct rg | Gap, optional tool |
| workspace-readiness | Keep R A | README, cli and its R | “Is coverage current?” → status. “Why is the provider unavailable?” → doctor | Gap, local setup |
| impact-review | Keep R A | README, cli and its R | “Who calls my staged changes?” → impact --staged. “Compare against main” → impact --base main. “Review checkpoint callers” → retained change evidence | factory-impact |
| change-verification | Keep R A | README, cli and its R, workspace-readiness | “Begin this task” → change begin. “Run frozen gates” → change verify. “Does this receipt apply?” → read change evidence | factory-verify owns story verification |
| evidence-question-docs | Rewrite to require a durable output for both inputs, R A | A and operations docs tests | “Save a cited routing note” → static search and source. “Document this receipt only” → stored evidence | explain, gap for receipt-only notes |
| codebase-health-audit | Keep R A T | A and operations docs tests | “Rank repository debt” → static search, inspect validation and fill T | repository-audit |
| preflight | Keep | operations docs tests | “Can we start this patch?” → static search and inspect constraints for go/no-go | factory-story, gap for standalone readiness |
| evaluate-evidence | Keep | operations docs tests | “What does this supplied search prove?” → assess citations and gaps | Gap for bundle assessment |
| recommend-collection | Keep | operations docs tests | “Which probe next?” → run one focused search or inspect the supplied receipt for a receipt gap | factory-research, gap for single-action advice |

The cli bundle includes R. The last three need only SKILL.md plus agent metadata and the bundle license.
Keep all ten independently installable.
For shared lifecycle steps, move story impact guidance to
`src/ai_factory/assets/skills/engineering/factory-impact/SKILL.md` and story
gate decisions to its sibling `factory-verify/SKILL.md` when consolidating.
Keep the old impact-review and change-verification paths as local command
guides and point lifecycle requests to those canonical catalog names.
Run `factory equip install --pack code_scout` with `--scope project --workspace PATH` for
`PATH/.agents/skills/<name>/` or `--scope global` for `~/.agents/skills/<name>/`.
Each installation copies complete sibling directories. Ralph delegates discovery to the
host. Factory equip uses catalog assets and its own publication plan.

Check command availability in `src/code_scout/commands/specs.py`.
**CLI gap:** preflight, evaluate-evidence and recommend-collection have
no dedicated subcommands. Their reasoning lives in the skills. Text lookup
uses external tools. Use the retained change commands for checkpoint questions.
The operations docs test checks workflow wording and command examples.
Cross-check setup against test_doctor.py, impact against test_impact_report.py
and test_verification_impact.py, and gates against test_verification_sessions.py
and test_verification_execution.py under tests/code_scout. Factory's
tests/ai_factory/test_assets.py checks packaged assets.

Manual routing checks for the proposed rewrites use the prompt pairs above.
“Would removing this API break callers?” selects cli while “Who calls my staged
changes?” selects impact-review. “Save a cited routing note” selects
evidence-question-docs while “Trace checkout” selects cli. “Document this
receipt only” selects evidence-question-docs while “Does this receipt apply?”
selects change-verification. These are decision checks against the descriptions,
with live host selection still unverified.

### Investigation routing checks (US-002)

Manual description checks use the same symbol across requests. Each neighboring
prompt names the expected alternative. Commands ran in a disposable Git fixture
with a scanned payment.py and an import and call in app.py.

| Matching prompt and route | Command and observed evidence limit | Neighboring prompt and route |
|---|---|---|
| Find checkout once in app.py → direct | `rg -nF checkout app.py` found lines 1 and 2. Scope ends at this file. | Find checkout repeatedly across packages → text-search |
| Trace checkout across files → cli | `code-scout -q checkout --engine static` ranked payment.py:1. Reading app.py:1–2 and payment.py:1 confirmed the import and call. Runtime execution remains untested. | List checkout occurrences across packages → text-search |
| Is the index stale after editing payment.py? → workspace-readiness | `code-scout status` returned ready and stale. Full scan coverage describes the previous scan. | What calls checkout in the staged diff? → impact-review |
| Which callers would lose checkout if removed? → cli | Use the same static trace. The observed call is a prospective risk. | Which callers does my staged checkout change affect? → impact-review |
| Review staged checkout impact → impact-review | `code-scout impact --staged` mapped payment.py from HEAD to index. Unstaged edits are excluded and stale relationships can miss callers. | Trace checkout before editing → cli |
| Find checkout repeatedly across Python files → text-search | With tgrep absent from PATH, `rg -nF checkout -g '*.py' .` returned three hits across two files. Imports and definitions also match. | Find checkout once in app.py → direct |

### Evidence routing checks (US-003)

Manual description checks used a disposable workspace after init and scan.
`code-scout -q checkout --engine static` returned payment.py:1. The source
defines checkout there, and app.py:1–2 imports and calls it. Each row limits
the evidence available to the stated request.

| Prompt | Route and stopping point | Neighbor and route |
|---|---|---|
| Save a cited Markdown note tracing checkout | evidence-question-docs → cite app.py:1–2 and payment.py:1 for the direct call. Runtime execution stays unobserved. | Trace checkout in chat → cli |
| Save a Markdown summary of checkout receipt R | evidence-question-docs → request stored evidence for R because the fixture has no receipt. | Does checkout receipt R still apply? → change-verification |
| Does this static hit prove checkout runs? | evaluate-evidence → Unobserved. The supplied hit lacks execution evidence. | Which probe would show checkout runs? → recommend-collection |
| Which check would locate checkout callers next? | recommend-collection → after static discovery propose `rg -nF checkout app.py` and stop. A call expression would identify a caller, an import alone would leave the question open. | Find checkout in app.py now → direct rg |
| Can we change the checkout return value to 2? | preflight → Not ready until the owner specifies whether callers require the old value. app.py:2 discards it. | Is the checkout index current? → workspace-readiness |
| Rank checkout test debt across this fixture | codebase-health-audit → record zero test files in the two-file inventory and no declared validation command. Rank the coverage gap first and leave runtime behavior unobserved. | Can we start the checkout patch? → preflight |

## Review Scout

[review_scout](review-scout.md) owns commands (CLI and envelopes), planning
(selection, grouping, rules and excerpts) and findings (observations and citations).
It reads Code Scout impact and verification services. Factory owns reviewer orchestration.

## Experimental Review Scout profiles

Shared modules live directly in `packages/scout-core/src/` with `index.py` as the public entry point. The relative link `src/scout_core` exposes the same files during development. Hatch maps the directory directly to `scout_core` in the wheel.

The private wheel includes packages/scout-core for shared configuration and
chat transport. Legacy engine tables support fast.model, verify.root_model
and verify.sub_model. Add `[profiles.audit]` with `target="verify.root_model"`
to config.toml. Review defaults to offline evidence inspection. Explicit
`--profile audit` permits one bounded call (default 16,000 excerpt characters).
Remote calls require per-request `--allow-remote`. Citations establish location
only and dependency coverage depends on existing evidence. Exit codes are
0 complete, 1 incomplete and 2 invalid input. See the [profile walkthrough](review-scout.md#experimental-profile-review).
