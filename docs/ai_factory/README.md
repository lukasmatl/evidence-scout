# AI Factory

Python package for Command Center provisioning. The independent
`factory --help` entry point accepts the historical command syntax and
`--json` result envelope. Commands pending migration report
`command-unavailable` (exit 2).

Use `factory design plan --assessment assessment.json --mapping mapping.json
--selection selection.json --json` to preview a scoped Command Center.
The preview binds input bytes, repository scope, selected policies and reused
file bytes. Include, reuse, defer and exclude choices remain planning-only.
Use `--saved` with a completed prior design to retain decisions and review deltas.
Use `--catalog` to display the verified option catalog.

For a read-only CLI smoke test, `factory design plan --assessment assessment.json
--mapping mapping.json --selection selection.json --dry-run --json` checks
that the three input files contain JSON objects. The explicit dry-run
extension returns a `dry-run-stub` diagnostic with exit 0 and an empty write
set. It performs no design validation or planning and emits no plan.

From the Evidence Scout repository root:

```sh
uv run --locked factory --help
uv run --locked code-scout --help
uv run --locked pytest tests/ai_factory
uv run --locked ruff check src/ai_factory tests/ai_factory
.venv/bin/python scripts/check_evidence_scout_comments.py
```

From implementation/evidence-scout, run `.venv/bin/python scripts/check_evidence_scout_comments.py`
offline. CI requires zero Python comment tokens under `src/` and
`tests/` across all four CLIs and shared libraries, including suppressions. Diagnostics use one-based lines and
columns. Hashes in strings and docstrings are allowed.

### Maintenance notes

- Setup checks the existing tree before writing and rechecks receipt identities
  before completion. Rollback removes only effects it can still identify.
  The UI renders live workspace inputs with the reviewed digests.
- Evaluator snapshots account for temporary directory probes inside the source.
  Keep the process leader unreaped until group signaling to prevent PID reuse.
  Descendants can retain pipes after the direct child exits. Version output
  alone cannot establish rule or configuration identity.
- Resolve manifest dependencies in topological order. Ticket traversal uses an
  iterative depth-first walk for long chains. Score reusable installations first.
  Legacy manifests can predate the evidence domain and engineering manifests.
  Upstream bundles share one authenticated license in the wheel.
- Compatibility exports load canonical helpers lazily, including private names.
  Demo observations record UI state, simulated writes and an extra condition.
  Coexistence tests reconstruct tracked and uncommitted inputs without ignored
  environments and retain the original dirty state for comparison.

See [Migration manifest](MIGRATION.md) for source provenance and scope.

## Module ownership

All paths below are relative to `src/ai_factory/`. Command modules own
parsing, help, dispatch and terminal output. Their dependencies implement
the domain operations. Shared utilities depend only on the standard library.

| Owner | Modules and responsibilities |
| --- | --- |
| Commands | `commands/cli.py` (dispatch and presentation), `commands/registry.py` (command definitions), `commands/options.py` (argument parsing and help) |
| Shared contracts and filesystem boundaries | `utils/diagnostics.py` (result envelopes and exit precedence), `utils/serialization.py` (canonical bytes and strict JSON parsing), `utils/scope.py` (path boundaries and identity) |
| Assessment and design | `planning/assessment.py` (repository findings), `planning/design.py` (design decisions), `planning/design_catalog.py` (option catalog) |
| Initialization | `initialization/init_plan.py` (scaffold planning and validation), `initialization/init_publication.py` (approved publication), `initialization/scaffold_files.py` (scaffold file handling) |
| Equip | `equip/equip_discovery.py` (installed skill discovery), `equip/equip_plan.py` (planning), `equip/equip_publication.py` (apply and recover), `equip/equip_reverse.py` (owned tree reversal) |
| Lifecycle | `lifecycle/inspection.py` (status and doctor), `lifecycle/maintenance.py` (update, remove and rollback), `lifecycle/setup_transaction.py` (shared init and equip transaction journals and publication) |
| Packaged assets | `resources/asset_store.py` (asset pin verification and lookup), `assets/` (resource bundle) |
| Skill helpers | `skills/skill_tools.py` (helper CLI), `skills/skill_input.py` (validated input), `skills/skill_artifacts.py` (artifact history), `skills/skill_policy.py` (policy bindings), `skills/skill_tickets.py` (ticket export), `skills/skill_verify.py` (verification evidence), `skills/tool_prerequisites.py` (bounded executable probes shared with assessment and CLI) |

The `factory` entry point resolves to `ai_factory.commands.cli:main`.
Existing imports from `ai_factory.cli`, `ai_factory.registry`,
`ai_factory.options`, `ai_factory.diagnostics` and
`ai_factory.serialization` continue through compatibility exports.
The original assessment, design, design catalog, init plan, init publication
and scaffold file modules also re-export their domain APIs. Planning depends
on assessment and catalog resources. Initialization consumes reviewed designs
and uses the shared setup transaction implementation for publication.
The original equip, inspection, maintenance, setup transaction and scope
modules also retain compatibility exports. Lifecycle inspection reads equip
receipts and maintenance history. Equip and initialization share the setup
transaction implementation; descriptor-bound scope operations serve all
three domains as well as planning.
The seven original skill helper modules retain explicit compatibility exports.
New callers should use the package paths above. The historical
`python -m ai_factory.skill_tools` invocation remains supported, including
its captured usage diagnostic. The `compat` package resolves documented legacy
imports lazily and keeps their explicit exports. The package root contains the
initializer and executable `skill_tools.py` and `asset_store.py` shims.
The resource verifier resolves the pinned bundle relative to the installed
package. Use `python -m ai_factory.resources.asset_store` to verify it.
The historical `python -m ai_factory.asset_store` remains supported. The original packaged
TypeScript helper references remain pinned and the Python equivalents are
documented below.

Use `factory assess --workspace . --repo checkout --json` to inspect a selected
repository, repeating `--repo` and `--exclude` for explicit multi-repository
scope. Findings cite bounded static signals and retain unverified check status.
For an inferred whole-workspace repository, Factory can consume existing
Code Scout coverage through `code-scout status --format json`. Assessment
does not initialize or scan an index. Missing, stale, partial or unavailable
coverage produces a degraded report.

Use `factory init plan --workspace . --assessment assessment.json --mapping
mapping.json --design reviewed.json --json` to preview a
new Command Center from a completed design. Init rechecks assessed evidence,
reuse references and the reviewed design, and publishes under `.evidence-scout/factory/` within the
selected workspace. An existing empty private directory (mode 0700) is accepted.
New centers have no nested Git repository. The plan includes file contents, SHA-256 hashes, directory
creation and numeric permission modes. Its canonical digest binds the complete
planned write set. The result envelope reports an empty actual write set.

Run `factory init` from the workspace root with `assessment.json`, `mapping.json` and `reviewed.json` there. For custom paths use
`factory init apply --assessment assessment.json --mapping mapping.json --design reviewed.json --json`.
Factory validates the inputs under the workspace lock and automatically saves
`assessment.json`, `mapping.json`, `reviewed.json` and `plan.json` in
`.evidence-scout/factory/init/`. Direct setup requires no approval file or prompt.
For interrupted runs use `factory init recover` with the same inputs and
`--run-id <reported-run-id>`. Keep the original inputs until setup succeeds.

For optional interactive review, the owner can issue a
one-hour fixture approval in a terminal with `factory init approve --plan plan.json
--assessment assessment.json --mapping mapping.json --design reviewed.json
--output approval.json`. Use a new output file. Then run
`factory init apply --plan plan.json --approval approval.json --json`.
Local approvals are unsigned. Anyone who can supply an approval file can claim owner approval. Keep reviewed files in a private directory. Factory checks the plan digest,
workspace, destination, input documents, write set and expiry. Publication
refreshes the private reviewed input documents under the workspace lock before
creating any destination files.

If publication is interrupted, use `factory init recover --plan plan.json
--approval approval.json --run-id <reported-run-id> --json` with the same
approved plan. Recovery validates the private journal and path receipts before
resuming. Reapplying a completed, unchanged plan reports `already-published`
with an empty write set. Occupied destinations, changed files, missing receipts
and ambiguous ownership are held for inspection. Recovery reports the actual
newly created paths, including their numeric modes.

To provision the optional synthetic behavior verification template, append
`--behavior-sample` to the reviewed `factory init plan` command above.
Review the added files under `behavior-sample/`, including the pinned asset
manifest identity, before saving the same init approval. Apply and recover
use the usual commands and re-render the selected sample as part of the
approved write set. The example's README documents the workspace root,
exact gate invocation, disposable repository setup, and baseline review
and promotion steps. Run it with both installed commands on PATH.
Existing default init and equip profiles retain their existing layouts.

Use `factory equip plan --workspace center --profile site-ts --json` to
preview pinned skills and tools for an existing single-repository Command
Center. The optional local `equip.site-ts.json` reports scoped tool states,
skill rights, occupied names and fixture discovery. Missing metadata and
unqualified required tools produce needs-input diagnostics. Optional tools
retain their bounded-inspection fallback. Existing skills are treated as
collisions and preserved. The preview binds the workspace document, directory
identity, profile and role assets, catalog closure and exact proposed file
hashes. The actual write set is empty and activation is disabled.

### Offline recommendation coverage

The bundled `factory-verification-design` skill designs and trials acceptance
gates across public interactions, including CLI output. A declared test script,
CI definition or script file suggests a place to investigate. These signals
cannot establish that an integration suite exists or that a CLI check passed.
`factory-architect` can draft a boundary decision from repository instructions
and caller evidence.

`factory-story` needs an authorized assignment and `factory-verify` needs an
approved verification packet. Managed execution also requires Code Scout and
admission. Static assessment cannot attest to those approvals. The
`code-scout-cli` skill collects static source evidence and requires an available
Code Scout executable. The presence of a script alone leaves that tool prerequisite
unresolved. Deployment readiness remains a gap on DevCast. A workflow file
alone provides no release qualification. Skills without manifests remain
unknown until reviewed.

The bundled reviews use nonempty package.json scripts as declared evidence.
`test:ui` suggests frontend engineering, `test:a11y` accessibility review,
`bench:render` performance review and `check:seo` SEO review.
`test:numeric-properties` suggests property testing for numerical invariants.
The bundle lacks a dedicated numerical correctness specialist. Owners must supply
independent rules for units, rounding and tolerances. Generic start and test
commands leave these review needs unknown. Each audit requires explicit
invocation. Script declarations establish neither execution nor results.

Equip apply accepts the reviewed preview and a local approval file. The approval binds
`planSha256`, the workspace identity, workspace ID, expiry and
`writeSet` (the preview's `proposedWrites`). The plan also binds directory
creation and numeric modes. Use `factory equip apply --workspace center
--plan equip-plan.json --approval equip-approval.json --json`.
For an interrupted run, use `factory equip recover` with the same arguments
and `--run-id <reported-run-id>`. Recovery checks pinned bytes and receipt
identities before resuming; changed paths are held for inspection. An
unchanged repeat reports `already-equipped` with no writes. Dispatch remains
disabled.

Use `factory equip reverse --workspace center --run-id RUN_ID --plan
equip-plan.json --approval reverse-approval.json --json` to undo a completed
fixture installation. Create a fresh approval for operation `equip reverse`,
using the original plan and its proposed file rows with action `delete`.
Reversal verifies the original intent, destination claim, absence before
publication, and every installed path's identity, bytes and mode. Any
unmanaged addition or drift holds the tree for inspection. The verified tree
moves atomically into the private equip journal, retaining ownership evidence
and restoring the original absence of the skills directory. Repeat the same
reverse command after interruption. A completed repeat reports
`already-reversed` with no writes. The original run cannot be applied or
recovered after reversal starts.

Use `factory status --workspace center --json` to inspect managed ownership,
file drift, pending setup or reversal runs, and the reported tool and check
metadata. `factory doctor --workspace center --offline --json` checks the
local scaffold and recovery state without requiring equip or qualified checks.
Both commands use read-only inspection with an empty write set. Unknown or
conflicting transaction records require recovery or inspection. Check results
are self-reported, and dispatch remains disabled.

Use `factory update --workspace center --plan --bundle bundle.json --json`
to review a reassessment. The bundle contains version 1 and local assessment,
mapping and selection document paths. The preview lists exact before/after
hashes and numeric modes, required coverage changes and proposed directories.
Its outer write set is empty.

Use `factory update --workspace center --apply update.json --approval
update-approval.json --json` with the exact saved preview bytes. Create a local approval containing version, issuer, operation,
bundle, planSha256 and expiresAt. Apply refreshes the preview under locks and
checks the managed init and maintenance receipts before publishing changes.
An unchanged fresh preview reports no writes. The private maintenance journal
retains original bytes, approved preview, staged identities and receipts for
inspection and future recovery. Pending runs block further updates.

Resume a pending update with `factory update --workspace center --resume RUN_ID
--approval update-approval.json --json`. Supply the original approval. Recovery
checks all prepared identities and existing receipts before performing remaining
writes. Ambiguous filesystem effects require inspection. A completed run can
be replayed without writes if its managed images still match.

Use `factory rollback RUN_ID --workspace center --plan --json` to preview
restoration of the latest update, including its receipt-confirmed effects if interrupted. Save the preview and create a separate
approval with operation `rollback apply`, and
the original run ID as `target` in place of `bundle`. Apply with `--apply`
and `--approval`, or resume an interrupted rollback with `--resume` and the
rollback preview digest. Modified managed paths block restoration. The original
journal remains intact and the rollback has its own sequential journal. Untouched
prepared paths remain at their original images; ambiguous effects hold for inspection.

Use `factory remove factory-story --workspace center --plan --json` to
preview removal of a journaled installed skill. The preview binds the exact
managed files, their hashes and numeric modes, the center identity and the
maintenance history. A local reference to the skill or a changed managed file
blocks removal. Apply the saved preview with `--apply` and `--approval` using
the distinct fixture remove issuer. User files and directories are preserved.
The maintenance journal retains the removed file images for approved rollback;
an interrupted removal can be resumed with `--resume` and its original approval.

### Skill artifact validation (US-018)

For the packaged `assets/references/skill-helpers.md` instruction
`node packages/core/dist/skill-tools.js validate-artifact`, use the installed
Factory Python environment:

```sh
python -m ai_factory.skills.skill_tools validate-artifact REVISION_JSON [REVISION_JSON ...]
```

The packaged reference is the sole direct validation invocation. Its other
historical helper invocations are inventoried as follows:

- `export-tickets`: factory-tickets and the helper reference.
- `assess-verification`: factory-verify and the helper reference.
- `require-code-scout`: prototype, factory-diagnose, factory-story,
  factory-migration, factory-tdd, bakeoff, factory-verify and the helper reference.

Those commands are outside this artifact-validation port. The original
asset bytes and pins remain intact. Supply oldest-first revisions with adjacent
Markdown files, plus one `--related-history` group per related input history.
Success emits the original id, revision and digest JSON; validation failures
emit a diagnostic on stderr and exit 1. This checks recorded approvals and
evidence consistency. Reviewer identity, authority and actual execution require
independent evidence. Policy bindings can be read using
`ai_factory.skills.skill_policy.pinned_policy_steps`, which verifies the raw policy
digest and parses gate declarations without running them.

### External tool prerequisites (US-019)

The baseline prerequisite commands are available independently of a Command Center:

```sh
factory scout require --operation factory-story --json
factory archify require --operation generate --json
factory dependency-cruiser require --json
python -m ai_factory.skills.skill_tools require-code-scout factory-story
```

Scout and Archify checks establish executable availability on PATH. The
dependency-cruiser adapter probes the external `depcruise --version` executable
and requires the baseline tested version 18.9.1. It runs in a disposable local
directory with isolated configuration and bounded, separate output streams.
Missing, unsupported, failed and malformed version probes return native
diagnostics and exit 2. Scout assessment continues to read the public
`code-scout status --format json` contract and degrades when coverage cannot be
established. Setup can operate without the optional Node tools.

The architecture generation, rendering, diagnosis, comparison and dependency
publication commands remain explicitly unavailable. Their full architecture
workflow is outside the setup prerequisite slice.

### Reviewed Ralph ticket export (US-020)

Use the installed Factory helper in place of the historical Node
`export-tickets` invocation:

```sh
python -m ai_factory.skills.skill_tools export-tickets PLAN.json
python -m ai_factory.skills.skill_tools export-tickets PLAN.json --approval APPROVAL.json --output NEW_DIRECTORY
```

Preview validates the approved specification and criterion histories relative
to the plan, requires each specification criterion to be assigned exactly once,
and checks the story dependency graph. Review the returned PRD and mapping,
then supply an approval object with decision "approve", a nonempty actor and
the preview digest. Export recomputes the preview and creates only a fresh
output directory containing `prd.json` and `criterion-map.json`. The latter
includes the recorded approval. An occupied output, including an interrupted
export, requires inspection before retrying. Failed publication emits stderr
and exits 1. Ralph execution remains external.

### Skill verification prerequisites (US-021)

Use the installed helper for the historical factory-verify assessment call:

```sh
python -m ai_factory.skills.skill_tools assess-verification --workspace WORK --story STORY --packet APPROVED_EXPORT_DIR --map-digest APPROVED_MAP_SHA256 --capture CAPTURE_JSON
```

The default provider queries the publicly installed `code-scout change evidence`
and `code-scout change show` commands. Gate execution and finish remain native
Scout operations. The helper validates the approved packet, capture identity,
policy bindings, exact gate artifact references, live applicability and optional
review artifact hashes. For explicitly approved local file inspection, use
`--provider local` without capture or review arguments. The helper emits a JSON
assessment and exits zero only when all criteria are supported.

### Combined local wheel installation

Follow the [root build instructions](../../README.md#build-and-install-both-clis).
The code-scout distribution contains both Python namespaces and both
executables. Activate the environment so Factory can discover Code Scout on
PATH. Use that environment's Python for module helpers. The combined wheel
is for private use while Factory asset redistribution remains unresolved.
Earlier separate builds in MIGRATION.md are historical.

Run `uv build --wheel` and then
`uv run --locked pytest tests/ai_factory/packaging/test_coexistence.py tests/ai_factory/packaging/test_assets.py`
to verify installed commands, assets, setup recovery and dirty-workspace checks.

### Setup cutover qualification (US-023)

The combined lifecycle replay and PATH restoration drill are documented in
[MIGRATION.md](MIGRATION.md#us-023-setup-qualification-and-cutover-disposition).
The Python runtime is held for cutover because completed rollback inspection
and subsequent equip reversal require further qualification. Retain the
legacy executable, and keep interrupted transactions with their original
runtime and approval. The replay captures live approval/write comparisons
and owner file images without touching the old installation or user projects.

### Explicit behavioral criterion review

Use an approved criterion with evidence type `gate`, a workspace gate mapping
such as `{"id":"behavior-compare","scope":"workspace"}`, and the JSON
success rule `{"kind":"behavior-scenario","scenario_id":"price"}` encoded as
a string. Set the review requirement to `Review observed scenario`. Export
and approve the criterion map through the existing ticket workflow. The gate
must be required and declare `behavior_report = true` in the admitted policy.

After native verification, inspect `code-scout change evidence RUN --format json`
in the workspace. Its validated behavioral reports and gate artifact references
identify the observed scenarios. An independent reviewer supplies the existing
approved review decision and artifact, with two additional observation fields,
`scenario_id` and `behavior_artifact_sha256` (the gate's
`behavior_report.sha256`). The existing criterion revision, map approval,
candidate, policy and run bindings remain mandatory. Supply the decision and
its approved digest with `--review` and `--review-digest`. Missing or
mismatched observations hold acceptance, and the criterion assessment shows
the scenario evidence and explicit human review requirement.

[Local founder rehearsal](founder.md)

## Set up an existing project

Run `factory setup --all` in the project or specify its directory.

```sh
factory setup --all --workspace ./project --dry-run --json
factory setup --all --workspace ./project --prd tasks/prd.json
factory setup --all --workspace ./project --prd tasks/prd.json --runner-draft input.json --json
```

Preview writes nothing. JSON reports each tool's path, actions, status and missing inputs. Exit zero can include Runner status `needs_configuration`. A PRD alone supplies stories. Setup leaves execution policy undecided until you provide bindings. No run starts.

Under `.evidence-scout/` each CLI owns its directory.

- **factory/** starts empty. Review the initialization plan before applying project choices.
- **code-scout/config.yaml** indexes the workspace root as `workspace` with a 1 MiB source retention limit.
- **review-scout/** uses built-in deterministic review with remote access disabled. LLM availability depends on local consent.
- **scout-runner/** discovers installed skills and an available provider (fallback codex), suggesting four iterations. A valid draft generates runner.toml and verification.toml. An existing root runner.toml takes precedence.

Save this workspace-relative input.json for a project with repo/src, .agents/skills/local/SKILL.md and story US-001 with one criterion. Choose editable paths and check argument arrays for your own project. Each criterion lists its check IDs in story order. Workers default to one and timeout to 1200 seconds.

```json
{
  "schemaVersion": 1,
  "provider": "codex",
  "iterations": 2,
  "repository": "repo",
  "skills": ["local"],
  "editable": {"US-001": ["repo/src/file.py"]},
  "checks": {"test": ["pytest", "-q"]},
  "criteria": {"US-001": [["test"]]}
}
```

After interruption, preview again and repeat the same command. Setup preserves existing settings and unrelated files. Resolve incomplete policy pairs or unsafe links before retrying.

### Interactive workspace setup

Install the optional UI with `pip install 'code-scout[tui]'`.
Run `factory setup` or `factory setup --tui --workspace . --prd tasks/prd.json`.
Add `--dry-run` for preview only. For Runner alone use
`scout-runner setup --tui --cwd . --prd tasks/prd.json`. Runner setup and init
default to line prompts.

The heading shows the current step above a menu or text field. Hints appear
below. Use arrows or type a choice number, Enter to continue, Esc to go back
and Ctrl+C to quit. Start in the current directory with native tool defaults
(deterministic Review, remote access off). Review planned changes before Apply.

The setup dry run uses Code Scout Git discovery. Review the JSON
`recommendation` before applying. A root checkout takes precedence over nested
checkouts. A folder containing one checkout suggests that checkout, while several
suggest a shared center. Empty or incomplete scans may require manual selection.
The tools plan still targets the requested workspace. To accept a different root,
repeat the preview with `--workspace` pointing to that root. Specify existing
sibling centers explicitly. Automatic parent center selection requires a matching
repository in workspace.json.

For unattended use run `factory setup --all --dry-run --json`, then remove
`--dry-run` to apply. JSON and Runner draft input require `--all`.

### Evaluator contract probe

Run `.venv/bin/python scripts/capture_evaluator.py` with uv and network access.
Keep the printed temporary directory private. The isolated tool's --version
printed `skillevaluator, version 1.5.0` (exit 0). Each Tier 1 run wrote
`skillevaluator-output-<20 digits>-<12 hex>.json`. Factory accepts one regular report up to 8 MiB per invocation. The valid example passed
with warnings (0). Missing frontmatter failed (1) with frontmatter_format.
Treat launch failures and missing reports as unavailable. Exit alone cannot
identify findings. Fixtures retain check names and required checks from the
reports alongside process exits. No optional audit flags were supplied.

Both reports recorded skillspector 2.13.7 and gitleaks 8.30.0.
The probe inherits PATH, so these versions describe the provisioned host.

Run `.venv/bin/python scripts/capture_evaluator.py --integration` separately
after syncing the project. Provide uv, curl, tar and network access. The harness
installs the evaluator in a private HOME and supplies missing scanners, checking
both versions above. Exit 75 indicates unavailable prerequisites or evidence.
A verified engineering pack can include blocks. Keep the printed directory private.
Only target counts, block counts and exit codes belong in shared results.

For CI, select **Actions → Factory Tier One → Run workflow** on a trusted
revision. The manual workflow runs locked Scout checks on Python 3.11 and
provisions the evaluator on Python 3.13 and SkillSpector on Python 3.12. It runs
`scripts/capture_evaluator.py --integration --tools DIR` with DIR pointing to
the provisioned bin directory inside a Linux network namespace without egress.
This mode skips installation and prints only counts and exit codes. The job
fails on exit 75, deletes temporary evidence and uploads no reports.

### Operating optional Tier 1 checks

Use a dedicated environment with uv and the verified versions below. Install
Gitleaks 8.30.0 from its platform release after checking its published checksum.
Put all three executables on PATH in the shell running Factory.

```bash
uv tool install --python 3.13 skillevaluator==1.5.0
uv tool install --python 3.12 skillspector==2.13.7
export PATH="$(uv tool dir --bin):$PATH"
skillevaluator --version
skillspector --version
gitleaks version
```

Evaluate and report default to the current directory. Resolve relative arguments
from that directory. Choose one selector or omit it for installed project skills.
An external directory needs SKILL.md. Replace ID placeholders with generated IDs.

```bash
factory equip evaluate --workspace .
factory equip evaluate --workspace . --pack code_scout
factory equip evaluate --workspace . --skill code-scout-change-verification
factory equip evaluate --workspace . --path ../external-skill --tier 1 --json
factory equip evaluate --workspace . --pack engineering --refresh
factory equip report --workspace .
factory equip report --workspace . --run-id RUN_ID --json
factory equip report --workspace . --run-id NEW_ID --compare OLD_ID
factory equip install --scope project --workspace . --pack engineering --evaluate
```

Exit 0 permits pass and warn. Block takes precedence over incomplete even
when some required checks were skipped. Evaluation returns 2 for block and 4 for incomplete. Both deny installation (4). Inspect
--json for completed checks and blockers. Usage errors return 64.
Project installation requires explicit --workspace and --scope project.
--evaluate scans every candidate fresh even with --dry-run, which records
history but skips installation writes. Back up and reconcile local edits before retrying.

Exclude `.evidence-scout/factory/evaluations/` in each target's .gitignore.
Keep index.json and runs/<uuid>/ private because raw reports can contain secrets.
Report reads the latest finalized attempt including failures without tools
(0 on retrieval, 2 for missing history). Compare with an earlier UUID.
Missing targets and skipped checks are unassessed. Review coverage and version changes.
Restore damaged history from a trusted backup or run evaluate --refresh for new evidence.
Refresh bypasses reuse and keeps earlier runs. Changes to skill content, modes,
identity, tool versions, rules, settings, schema or policy invalidate reuse.
Incomplete or unverifiable evidence requires fresh checks.

For incomplete runs check PATH and restore the pinned versions above. Check
scanner availability and resource limits after timeouts (10 seconds for probes,
180 seconds per validation), then retry with --refresh. Static checks cannot
establish effectiveness or guarantee network isolation. Use external network
controls. The manual CI job requires provisioned tools and fails on unavailable
prerequisites (75). Wizard evaluation and Tiers 2 and 3 remain disabled for future work.

### Running Factory from a package

Run `factory setup --all --dry-run --json` at the root and again inside a
package. Compare repositoryScope and the factory tool path. Then try
`factory status`, `factory doctor --offline` and `factory equip plan --profile engineering`.
Initialization and installation still require reviewed plans and approvals.

- Standalone Git checkout without a sibling center uses .evidence-scout/factory under the checkout.
- In a multi-repo workspace initialize one shared .evidence-scout/factory above the checkouts.
- Keep an existing sibling center in place. Select it explicitly with
  `factory status --workspace ../center` or pass its path to doctor, setup or equip plan.
