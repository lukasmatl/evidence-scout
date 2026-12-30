# Scout

Scout is a Python toolkit for exploring repositories, checking changes, and setting up project workflows. One private distribution, `code-scout`, installs four commands.

| Command | What it does | Start here |
| --- | --- | --- |
| `code-scout` | Find Git checkouts, index source, trace dependencies, assess change impact, and run local verification gates. | [Git inventory](#local-git-inventory) · [Index and query](#index-and-query-a-workspace) · [Verification](#dirty-workspace-change-verification) · [Invariants](#invariants) |
| `review-scout` | Plan a review, collect bounded source excerpts, and inspect evidence for a Git change or verification run. | [Review Scout](#review-scout) |
| `factory` | Assess a repository, generate architecture diagrams, provision a Command Center, and install agent skills. | [AI Factory](#ai-factory) · [Skills](#agent-skill-selection) |

## Quick start

From this checkout, use Python 3.11 or newer and [uv](https://docs.astral.sh/uv/).
This example indexes the checkout and searches it locally without a model or API key.

```sh
uv sync --locked
uv run code-scout init --workspace .
uv run code-scout scan --workspace .
uv run code-scout status --workspace .
uv run code-scout -q "snapshot" --engine static --workspace .
```

For another project, replace `.` with its path. Run `init` once per workspace. Add `.evidence-scout/` to each member repository’s `.gitignore` before scanning.
It creates `.evidence-scout/code-scout/config.yaml`. A scan writes a local SQLite index and can
retain source text under `.evidence-scout/code-scout/`. Keep that directory private.
Use `code-scout watch` for incremental updates and `code-scout graph inspect`
to inspect graph counts and quality findings. See [how evidence becomes a graph](docs/evidence-architecture.md).

Examples using bare commands assume an activated environment or an installed wheel.
From the checkout, prefix them with `uv run`.

## Local Git inventory

Point discovery at a parent directory to find multiple checkouts. No index,
model, or fetch is required. Copy a selector from the first command and use
the same workspace for the next two.

```sh
code-scout repos list --workspace . --status --format json
code-scout repos show SELECTOR --workspace . --format json
code-scout repos history SELECTOR --workspace . --path README.md --limit 20 --format json
```

- `list` reports paths, selectors, and purpose with source citations. Add `--status` for branch, upstream, and working tree counts.
- `show` breaks down names, descriptions, manifests, languages, and conflicting metadata. Check the cited sources before relying on an inferred purpose.
- `history` follows first parents. Use `--range BASE..TIP` to narrow the revision range. The limit of 1–100 commits applies before path filtering, so an empty result can miss older changes.

Discovery skips symlinks and Git internals. Defaults are `--max-depth 8` and
`--max-checkouts 200`. Inspect truncation and omission reasons before treating
the inventory as complete. Selectors depend on workspace-relative paths.

## Index and query a workspace

Use `--engine static` for local search after scanning. Omitting `--engine` selects
`fast`, which requires a configured model endpoint. See [model configuration](#global-model-configuration).

### Check freshness and impact

Check that the index is usable and still matches the workspace before reviewing
a change:

```sh
uv run code-scout status --workspace .
uv run code-scout doctor --workspace .
```

`status` reports index state, content-hash freshness, changed paths, scan scope,
extractor and language coverage, and concrete scan or setup recommendations.
`doctor` separates workspace/index, extractor, grammar, optional integration,
and model-routing checks; it does not probe configured endpoints. After staging
exactly the change to review, request a local, cited impact report:

```sh
uv run code-scout impact --workspace . --staged
```

To review committed work on the current branch against its merge base with
`main`, use:

```sh
uv run code-scout impact --workspace . --base main
```

`--staged` excludes unstaged working-tree edits. `--base main` compares the
merge base of `main` and `HEAD` with `HEAD`; it does not include uncommitted
index or working-tree edits. Impact mappings are trusted only when the indexed
SHA-256 matches the exact selected old or new Git blob. Empty results are not a
safety or test-coverage claim: review coverage gaps, traversal truncation, and
whether test candidates are evidence-linked or only inferred by naming
convention. Impact supports one configured Git repository per impact
request.

See the [status-to-impact operations workflow](docs/operations.md#status-to-impact-workflow)
for output fields, exit codes, limits, and remediation.

The scan writes code-scout's local SQLite graph data to `.evidence-scout/code-scout/code-scout.db`. Default scans
use built-in, dependency-light extractors, including `symbol_extraction` for
multi-language symbol and relationship extraction. Optional external process
extractors are skipped unless they are requested explicitly.

`code-scout init` enables `symbol_extraction` in `.evidence-scout/code-scout/config.yaml` by default:

```yaml
extractors:
  symbol_extraction:
    enabled: true
```

Set `enabled: false` to disable the multi-language symbol extractor for a
workspace.

Ask a configured exploration engine about the workspace:

```sh
uv run code-scout --workspace . --engine fast \
  --query "Locate the authentication middleware"
```

Use `--engine static`, `--engine fast`, or `--engine verify`. The `static`
engine returns deterministic, local-index backed, evidence-only results from the
index produced by `scan`.

```sh
uv run code-scout -q "implement X" --workspace . --engine static
```

Static text output is intended for humans choosing likely starting points before
implementation. Static JSON output carries the same evidence-only result in a
machine-readable shape for orchestrator skills and agents that need local,
deterministic evidence before implementation:

```sh
uv run code-scout -q "implement X" --workspace . --engine static --format json
```

### Retained-evidence workflow

Each successful scan publishes a retained snapshot and, for eligible local text
files, stores immutable source bytes in the local `.evidence-scout/code-scout/code-scout.db`.
The default retention limit is 1 MiB per source; configure a smaller or larger
bounded capture in `.evidence-scout/code-scout/config.yaml`:

```yaml
source_retention:
  max_bytes: 1048576
```

For a reproducible A/B review, scan A, record its snapshot ID, change a source
without changing its line count, then scan B:

```sh
uv run code-scout scan --workspace .
uv run code-scout snapshot list --workspace . --format json
# edit a source file, keeping its line count unchanged
uv run code-scout scan --workspace .
uv run code-scout changes --workspace . --from SNAPSHOT_A --to SNAPSHOT_B
uv run code-scout snapshot show SNAPSHOT_A --workspace .
uv run code-scout evidence show SOURCE_REVISION_A --workspace .
```

A citation with its complete `repository_id`, `source_revision_id`, and
`content_sha256` reports `historical=verified`; live bytes that differ from its
retained bytes report `freshness=stale`. `fresh` means exact live-byte equality.
Missing identity is `revision-unknown` / `unknown`, rather than a guess. These
source labels establish identity and freshness only: citation integrity, a high
confidence score, or a valid line range does not establish behavioral truth.
Retained bytes can still be read after the live file is deleted. Automatic
pruning, historical-query replay, and full event sourcing are intentionally
deferred.

The `static` and `verify` engines require a completed scan; the
repository-reading engines do not produce static export or documentation
artifacts.

For broad tree-sitter grammar support, install the optional grammar extra:

```sh
uv sync --extra tree-sitter-all
```

This adds the core `tree-sitter` package plus supported grammar bindings for
languages such as Python, JavaScript, TypeScript, Go, Rust, Java, C/C++, Ruby,
C#, Kotlin, Scala, PHP, Swift, Lua, Zig, Dart, Elixir, Julia, Bash, and SQL.
If a grammar is not installed, code-scout degrades gracefully for that file: the scan
continues and other extractors can still contribute graph data.

### Optional Extractors

The LSP extractor is opt-in because it requires a language server. For
TypeScript workspaces, install or otherwise make `typescript-language-server`
available on `PATH`, or configure `extractors.lsp.command` or
`extractors.lsp.connect` in `.evidence-scout/code-scout/config.yaml`. Then run:

```sh
uv run code-scout scan --workspace . --extractor lsp
```

Graphify is code-scout's primary code graph provider. It owns symbols, modules,
imports, calls, code services, and repository graph facts. code-scout's built-in code
extractors are fallback or complementary sources: they fill Graphify coverage
gaps, validate uncertain code evidence, or emit distinct facts such as inferred
HTTP usage.

The Graphify extractor needs an external graph source. When the `graphify` CLI
is available on `PATH`, a default scan runs `graphify update .` and reads the
generated graph from `.evidence-scout/code-scout/graphify-out/graph.json`. You can also configure
`extractors.graphify.command` to run a command that prints code-scout-shaped graph
JSON, or `extractors.graphify.json_path` to read a generated JSON file from the
workspace. You can run Graphify alone:

```sh
uv run code-scout scan --workspace . --extractor graphify
```

### Optional dede verification enrichment

For a scanned .NET workspace, verification can import an existing
[dede](https://github.com/mitkox/dede) graph. Generate and refresh the graph
separately, then configure its workspace-relative path:

```yaml
enrichment:
  dede:
    enabled: true
    graph_path: .evidence-scout/code-scout/dede-graph.json
    executable: dede
    max_age_seconds: 86400
```

code-scout never starts or scans with dede during a verification query. It
checks the configured executable only for availability diagnostics, validates
every imported source location against the selected workspace, and retains
the base scan-backed evidence when the executable or graph is missing, the
schema is incompatible, or graph metadata is stale.

Generated data and artifacts live under `.evidence-scout/code-scout` by default:

- `.evidence-scout/code-scout/config.yaml`: workspace configuration created by `code-scout init`
- `.evidence-scout/code-scout/graphify-out/graph.json`: default Graphify code graph input created by
  `code-scout scan` when the `graphify` CLI is available
- `.evidence-scout/code-scout/code-scout.db`: local SQLite graph data created by `code-scout scan`

## Invariants

Use `code-scout invariant` to discover recurring guards and check reviewed rules against retained snapshots.
Analysis uses retained Python (`.py`) sources within the selected directories.
After scanning, replace A and B with IDs from `code-scout snapshot list`.
Discovery proposes candidates. Review examples and exceptions before saving
selected rules in `invariants.json`. See the [rule specification](docs/invariant-scout.md).

```sh
code-scout invariant discover --snapshot A --scope src
code-scout invariant check --snapshot A --rules invariants.json
code-scout invariant diff --from A --to B --rules invariants.json
```

## Dirty-workspace change verification

Change verification records frozen, content-addressed checkpoints for explicitly
selected Git worktrees and runs a declared local gate profile against the whole
candidate. It supports dirty, multi-repository sessions and single-repository
sessions without an index, scan, model, or network service. See the
[disposable multi-repository workflow](docs/change-verification-workflow.md) and
the [verification contracts](docs/change-verification-contracts.md) for lifecycle,
input ownership, historical applicability, and trust limits.

This product workflow is distinct from `code-scout --engine verify`, which is
model-backed evidence analysis. The dedicated
[`code-scout-change-verification`](src/ai_factory/assets/skills/code_scout/code-scout-change-verification/SKILL.md)
skill routes deterministic gates and receipt inspection without an index or model.

### Behavioral comparisons

Use `code-scout behavior capture` to stage a baseline proposal, `behavior compare`
to compare reviewed observations, and `behavior diff` to inspect historical
differences and whether they still apply. The [verification walkthrough](docs/change-verification-workflow.md)
covers HTTP, SQLite, and optional browser checks.

## Review Scout

Review Scout reads local evidence offline by default. Choose one selector per
command. Use `--staged` for the index, `--base main` for committed changes since
the merge base, or `--run-id RUN` for retained verification evidence.

```sh
review-scout plan --staged --format json
review-scout context --staged --bundle BUNDLE --max-characters 8000 --format json
review-scout review --staged --format json
```

Replace `BUNDLE` with a `bundles[].id` from the plan. Git review covers tracked
TypeScript files (`.ts`, `.tsx`, `.mts`, `.cts`) in one repository. Unstaged edits
are excluded. Missing graph evidence leaves dependency coverage unknown.
See the [review walkthrough](docs/review-scout.md).

### Review Scout rules

Supply a workspace-local regular UTF-8 JSON file (maximum 64 KiB, .json suffix, no symlinks).

```json
{"schema":"review-rules/1","rules":[{"id":"api","revision":"1","axis":"spec","globs":["src/**/*.ts"],"language":"typescript","criteria":["C1"],"skills":["factory-review"]}]}
```

Use unique rule IDs and one axis per rule (spec or standards). Skills are caller-selected inert strings and may form an empty array. Omit language for any path. TypeScript covers .ts, .tsx, .mts and .cts. Each rename side matches independently against the entire case-sensitive repository path. A star matches within one component and ** spans zero or more components. Other allowed characters are letters, digits, underscore, space, @, plus, hyphen and dot with slash separators. All matches are guidance because this resolver has no trusted policy binding. Pass the returned digest as rules in scope inputs. Rule order and JSON formatting are immaterial. Array order within a rule is significant.

### Experimental Review Scout profiles

The private wheel includes `scout_core` for shared configuration and
chat transport. Legacy engine tables support fast.model, verify.root_model
and verify.sub_model. Add `[profiles.audit]` with `target="verify.root_model"`
to config.toml. Review defaults to offline evidence inspection. Explicit
`--profile audit` permits one bounded call (default 16,000 excerpt characters).
Remote calls require per-request `--allow-remote`. Citations establish location
only and dependency coverage depends on existing evidence. Exit codes are
0 complete, 1 incomplete and 2 invalid input. See the [profile walkthrough](docs/review-scout.md#experimental-profile-review).

## AI Factory

Start with an assessment and preview the skills that would be copied into a project.

```sh
factory assess --workspace . --repo . --json
factory equip catalog --help
factory equip install --workspace . --scope project --pack code_scout --dry-run
```

If Scout coverage is unavailable, assessment can return `degraded` with exit
code 1. Read the diagnostics to see what file inspection covered.

| Goal | Commands |
| --- | --- |
| Map project architecture | `factory architecture generate`, `diagnose`, `render`, and `diff` produce or compare models, findings, and diagrams. Dependency checks and exports use dependency-cruiser. |
| Set up a managed project workspace | Preview with `factory design plan` and `factory init plan`. Apply an approved plan with `factory init apply`. |
| Manage skills | Inspect installed skills, recommend and resolve dependencies, then review `factory equip plan` before `factory equip apply`. |
| Maintain a Command Center | Use `factory status` and `factory doctor` to inspect drift or interrupted work. Update, remove, and rollback commands manage published changes. |

The `preflight`, `freeze`, `verify`, `batch`, and `release` workflows cover local
fixture trials and their evidence. See the [Factory guide](docs/ai_factory/README.md)
for prerequisites, approvals, and distribution restrictions.

## Agent skill selection

The repository distributes agent workflows as self-contained directories under
`src/ai_factory/assets/skills/code_scout/`. Choose one top-level workflow from the request; the specialized
skills are alternatives to the general CLI workflow, not mandatory nested
calls.

| Skill | Purpose | Trigger examples | Prerequisites | Expected output |
| --- | --- | --- | --- | --- |
| [`code-scout-workspace-readiness`](src/ai_factory/assets/skills/code_scout/code-scout-workspace-readiness/SKILL.md) | Check index freshness and evidence coverage, or diagnose local setup. | “Is the index current?” “Why is verify unavailable?” | A workspace path; `status` can report missing state, so an existing index is not required. | A read-only status/doctor report with observed gaps and concrete remediation. |
| [`code-scout-impact-review`](src/ai_factory/assets/skills/code_scout/code-scout-impact-review/SKILL.md) | Review the cited impact of staged or committed branch changes. | “Review what I staged.” “What changed from main?” | One local Git repository, an explicit staged/base selection, and Code Scout index evidence for graph-backed conclusions. | Comparison identity, changed seeds, cited affected paths, test candidates, and limitations. |
| [`code-scout-text-search`](src/ai_factory/assets/skills/code_scout/code-scout-text-search/SKILL.md) | Use optional tgrep for repeated, broad exact-text searches while preserving direct-search checks. | “Repeatedly find this configuration key across all packages.” | tgrep plus a complete index for indexed use; otherwise the workflow falls back to bounded `rg`. | Text-occurrence candidates and explicit search/index limits, never inferred call relationships. |
| [`code-scout-change-verification`](src/ai_factory/assets/skills/code_scout/code-scout-change-verification/SKILL.md) | Execute a frozen local gate profile or inspect its retained receipt. | “Run the required checks for this session.” “Does this green receipt still apply?” | Explicit authorized session/change/run context for lifecycle actions; receipt inspection is read-only. No scan, graph, or model is required. | Candidate- and policy-bound gate receipt, or historical outcome and current-applicability limits. |
| [`code-scout-cli`](src/ai_factory/assets/skills/code_scout/code-scout-cli/SKILL.md) | Explore a non-trivial concept or cross-file flow with static retrieval, exact search, source inspection, and model engines when needed. | “Trace request routing across services.” “Verify this bounded behavior.” | `.evidence-scout/code-scout/code-scout.db` for the required static pass and verify; configured endpoints only for selected model-backed engines. | Ranked starting points followed by inspected, cited findings or clearly named evidence gaps. |

The pack also includes repository discovery, Git history, invariant discovery
and verification, codebase health audits, preflight checks, evidence evaluation,
evidence question documentation, and collection recommendations.
Browse the [complete skill directory](src/ai_factory/assets/skills/code_scout/).

### Make the skills visible to Ralph's agent

Use `factory equip install` to copy a pack and its dependencies into the selected agent discovery directory.
Choose `factory` (ai-factory and command-center-design), `code_scout`, `engineering`, `product`,
`specialists`, `verification`, `communication`, `founder`, or `all` for every pack.
The installer copies skill files and bundled resources. External tools required by a workflow need separate setup.
Add `--dry-run` to preview. Repeating the command skips identical copies and stops on conflicting files.

```sh
# Factory repository or another project
factory equip install --pack code_scout --scope project --workspace /path/to/repo
# Current user across repositories
factory equip install --pack factory --scope global
# Preview all packs
factory equip install --pack all --scope global --dry-run
```

Project installs use `<repo>/.agents/skills/` and global installs use `~/.agents/skills/`.

Install complete directories from [the Scout pack](src/ai_factory/assets/skills/code_scout/).
Keep each bundle together: `SKILL.md` is the
entrypoint, linked references contain detailed guidance, and `agents/openai.yaml`
supplies OpenAI-agent presentation metadata where present. The checked-in copy
is a shipped package; it is not evidence that the package is installed or
discoverable by a particular host. Make the required directories available
through the chosen agent's documented project-level skill discovery mechanism—
for example, copy the complete packages into `.agents/skills/` for an
agent configured to scan that repository-local root—or point the agent at the
checked-in files when its host supports explicit skill paths. Verify the skill
names appear in that agent's available-skill inventory.

For the complete Scout pack, install all 14 sibling directories from `src/ai_factory/assets/skills/code_scout/` together. Keep their
`code-scout-*` names so existing Ralph prompts resolve. For approved stories,
use [factory-impact](src/ai_factory/assets/skills/engineering/factory-impact/SKILL.md)
for impact and [factory-verify](src/ai_factory/assets/skills/engineering/factory-verify/SKILL.md)
for acceptance. Run `factory equip plan --workspace center --profile site-ts --json`
with your center and profile. Check the selected skills and conflicts before
[applying the approved plan](docs/ai_factory/README.md). Check each name
appears once in the agent inventory across both discovery roots.

Ralph invokes the agent selected by `agent = ...` in `.ralph-tui/config.toml`;
it does not itself install or register these packages. Committing a directory
under `src/ai_factory/assets/skills/code_scout/`, installing tgrep, or installing the Code Scout CLI therefore
does not guarantee that every Ralph agent can discover the skill or will select
it. Configure and verify discovery for the actual agent host. No repository
setup step should silently install global skills or change user-level agent
settings. Until that authorized host inventory has actually been checked, record
manual discovery as unverified rather than claiming that a shipped package is
installed.

### Prompt routing examples

| Example prompt | Intended route | When this workflow is unnecessary |
| --- | --- | --- |
| “Check whether the Code Scout index is fresh and has relationship coverage.” | `code-scout-workspace-readiness`; run `code-scout status --workspace . --format json`. | Skip it when freshness and extraction coverage do not affect the request. |
| “Diagnose why Code Scout model verification is unavailable here.” | `code-scout-workspace-readiness`; run status first, then `code-scout doctor --workspace . --format json` for the setup gap. | Doctor is unnecessary when a current status result answers the readiness question and no setup diagnosis was requested. |
| “Review what I have staged before I commit.” | `code-scout-impact-review`; run `code-scout impact --workspace . --staged --format json`. | Skip it for unstaged working-tree review or ordinary source lookup; the command intentionally selects only the Git index. |
| “Review this branch against main and tell me what it affects.” | `code-scout-impact-review`; verify the local ref, then run `code-scout impact --workspace . --base main --format json`. | Skip it when there is no Git comparison or when the desired base is not known yet. |
| “Find every exact reference to `CODE_SCOUT_HOME` across this large workspace.” | `code-scout-text-search` when repeated breadth makes an already-ready tgrep index useful; otherwise use bounded `rg`. | Skip the indexed workflow for a cheap one-off search or when tgrep state is missing, incomplete, or uncertain. |
| “Run the required checks for this session.” | `code-scout-change-verification`; execute the frozen `change verify` profile for the supplied active task or explicit session. | Ask only when the supplied context cannot identify the authorized session/change or policy selection; do not scan or invoke a model. |
| “Does this old green receipt still apply?” | `code-scout-change-verification`; use the read-only `change show`/`change evidence` record and report historical outcome separately from current applicability. | Skip gate execution unless the user asks for a fresh verification run. |
| “Trace how request routing crosses modules.” | `code-scout-cli`; begin with a focused `--engine static` query, inspect source, then use `fast` only for an unresolved localization/flow gap. | Skip it when one exact current-source lookup fully answers the question. |
| “Where is `CODE_SCOUT_HOME` defined?” | No skill: use a bounded `rg` lookup. | The heavier readiness, impact, indexed-text, and semantic/model workflows add no useful evidence. |

## Global Model Configuration

For the complete local/remote endpoint matrix, alias and opt-in fallback policy,
provider provenance, Serena/dede setup, security boundaries, trajectory retention,
and cleanup, see the
[engine selection and local-first operations guide](docs/operations.md).

Model-backed engines read routing only from `~/.evidence-scout/code-scout/config.toml`; the
workspace `.evidence-scout/code-scout/config.yaml` remains limited to workspace scanning,
navigation, evidence enrichment, and output settings. Create and inspect the
global configuration with:

```sh
code-scout config init
code-scout config path
code-scout config show
code-scout config validate
```

Set `CODE_SCOUT_HOME` to use a different global directory. Each model target
selects an OpenAI-compatible `base_url` and `model`. Remote targets reference a
secret by environment-variable name through `api_key_env`; the secret itself
is never stored in TOML or printed by `config show`. Loopback endpoints may be
configured without authentication. The `verify` engine has independent
`root_model` and `sub_model` targets.

### Recursive verification with rlm-cli

The optional `verify` engine sends only a frozen, scan-backed evidence pack and
its evidence identifiers to a native adapter matching rawwerks/rlm-cli's pinned
`rlm.RLM` API. It never places the whole repository in the root prompt. The
default local environment needs no Docker:

```toml
[engines.verify]
isolation = "local"
max_iterations = 40
max_sub_calls = 16
max_output_characters = 20000
timeout_seconds = 300
max_total_tokens = 64000
```

Install the exact optional provider revision used by the referenced rlm-cli:

```sh
uv pip install "rlm @ git+https://github.com/rawwerks/rlm.git@9a95a2bb38a73499473bc830b5b1b0806e79ce47"
```

Local mode runs provider-generated Python in rawwerks/rlm's host-process
`LocalREPL`; use `isolation = "docker"` plus `isolation_image` when the evidence
or model is not trusted. Root and sub-model endpoints, authentication, timeouts,
token limits, and generation parameters remain independently configurable.
Redacted JSONL trajectories are written beneath `.evidence-scout/code-scout/trajectories/verify`.

### OpenHands CodeScout

Select the endpoint-backed localization engine with:

```sh
code-scout --engine fast --workspace . --query "Locate every caller of route_request"
```

The `fast` engine supports the released OpenHands CodeScout 1.7B, 4B, and 14B
checkpoint identifiers through an externally managed OpenAI-compatible endpoint.
It does not download weights or start a server. `code-scout config show` reports
the selected checkpoint size and whether endpoint configuration is ready. Its
readiness status is configuration-only and does not make a network request.

Published CodeScout quality results come from Python code-localization
evaluations. They do not establish or imply validated localization quality for
multilingual repositories; assess non-Python languages against your own
representative workspaces before relying on the engine.

## Migrating Existing Workspaces

The workspace-state rename is a hard cut. code-scout does not discover, read,
write, or recreate state under the retired product's state directory. Back up
or remove that directory, run `code-scout init --workspace .`, review the new
`.evidence-scout/code-scout/config.yaml`, and run `code-scout scan --workspace .` to build a
fresh `.evidence-scout/code-scout/code-scout.db`. Do not copy the retired database into the new
state directory; rescanning also prevents legacy-branded metadata from carrying
forward into newly persisted artifacts.

## Optional global installation with Graphify and RLM

From a repository checkout, install or refresh the global `code-scout` command:

```sh
./scripts/install-local-tool.sh
```

The script requires `uv` on `PATH`. It force-reinstalls and refreshes both the
Graphify CLI and this checkout with Python 3.12, then confirms that
`code-scout` is available on `PATH`. By default, Graphify is installed from the
`graphifyy` package; set `CODE_SCOUT_GRAPHIFY_PACKAGE` to install a different
package or local path:

```sh
CODE_SCOUT_GRAPHIFY_PACKAGE=/path/to/graphify ./scripts/install-local-tool.sh
```

The `code-scout` installation includes the pinned rawerks RLM revision used by
optional scan and `verify` workflows. Any arguments passed to the script are
forwarded to its `uv tool install` invocation for `code-scout`. The `fast`
engine talks directly to its configured OpenAI-compatible CodeScout endpoint
and needs no additional provider package.

## Development

Scout contributors should follow the strict [package ownership map](docs/package-ownership.md):
first-party imports use an owning subpackage, and root-level compatibility modules
are not permitted.

Install dependencies and create the local uv environment:

```sh
uv sync
```

Run tests:

```sh
uv run --locked pytest
```

Run a whole CLI suite or narrow it to one feature by appending its folder name.
Keep shared fixtures at the CLI level and put new tests in the feature folder
for the behavior they exercise.

| CLI suite | Example feature folders |
| --- | --- |
| `tests/code_scout` | `git`, `indexing`, `invariants`, `verification` |
| `tests/ai_factory` | `planning`, `setup`, `lifecycle`, `skills` |
| `tests/review_scout` | `evidence`, `analysis`, `model`, `profiles` |

Each suite also has `cli/` for command behavior and `packaging/` for distribution checks.

```sh
uv run --locked pytest tests/code_scout
uv run --locked pytest tests/ai_factory
uv run --locked pytest tests/review_scout
uv run --locked pytest tests/code_scout/invariants
```

## Build and install all three CLIs

All commands share the root manifest and lock. Build and install into a fresh environment with:

```sh
uv build --wheel
uv venv .venv-tools
uv pip install --python .venv-tools/bin/python dist/code_scout-0.1.0-py3-none-any.whl
.venv-tools/bin/code-scout --help
.venv-tools/bin/factory --help
.venv-tools/bin/review-scout --help
```

Use the [Factory guide](docs/ai_factory/README.md) for provisioning and
asset redistribution restrictions. The root test suite covers all three CLIs.

Run lint checks:

```sh
uv run ruff check src tests
uv run ruff format --check src tests
```

Run the CLI:

```sh
uv run code-scout --help
```

### Sample target projects

The TypeScript monorepo and mixed .NET/TypeScript OKF export-gap inputs are
materialized as disposable projects. From the Scout root, generate either
project and initialize it before scanning:

```sh
fixture_dir=$(mktemp -d)
uv run python -m tests.code_scout.project_fixtures typescript-monorepo "$fixture_dir/monorepo"
uv run code-scout init --workspace "$fixture_dir/monorepo"
uv run code-scout scan --workspace "$fixture_dir/monorepo"

uv run python -m tests.code_scout.project_fixtures okf-export-gaps "$fixture_dir/okf"
uv run code-scout init --workspace "$fixture_dir/okf"
uv run code-scout scan --workspace "$fixture_dir/okf"
```

The generated projects retain their original source paths and package metadata.
Their manifests describe the target projects for extraction. No Node installation
or TypeScript build is required to scan them.

### Offline distribution check

From this directory with a populated uv cache and development environment, run in a disposable shell on macOS with Git available.

```sh
export UV_CACHE_DIR="$(uv cache dir)"
export HOME="$(mktemp -d)" CODE_SCOUT_HOME="$(mktemp -d)"
export UV_OFFLINE=1 GIT_TERMINAL_PROMPT=0 PYTHONDONTWRITEBYTECODE=1
.venv/bin/python -m pytest -q tests/ai_factory/packaging/test_assets.py tests/ai_factory/skills/test_install_skills.py
.venv/bin/python -m pytest -q tests/ai_factory/packaging/test_factory_scout_wheel.py tests/review_scout/packaging/test_shared_wheel.py
```

Allow several minutes for local wheel builds. The shared wheel tests exercise Code Scout and Review Scout and repeat `factory equip install --scope project --workspace PATH --pack code_scout` in a temporary project. A local skill edit makes installation exit 2 and preserves the edit. These checks cover packaged workflows offline. Live model quality and remote Git operations remain outside their scope.

## Scout Runner

From an installed Runner terminal in a project with no `.evidence-scout`, start with

```sh
scout-runner run --prd ./tasks/prd.json
```

For an empty project, first install a supported provider such as Codex, run
`factory equip install --pack engineering --scope project` for missing skills,
create `tasks/` and save this as `tasks/prd.json`.

```json
{"name":"Demo","userStories":[{"id":"A","title":"Greeting","description":"Print hello","priority":1,"passes":false,"acceptanceCriteria":["hello.py prints hello"]}]}
```

1. Accept the PRD path. If Ralph settings exist, only valid agent and maxIterations
   values are offered as optional defaults. Runner leaves both input files intact.
2. Choose an available provider, iteration limit and installed project skills.
3. Enter `hello.py` as the editable path. Enter `+` to define a check,
   name it `syntax`, enter `python -m py_compile hello.py`, then select `syntax`
   for the criterion.
4. Review and type `confirm` to save `.evidence-scout/scout-runner/runner.toml`
   and `.evidence-scout/scout-runner/verification.toml`. Decline launch in
   the preview or press Enter at the core terminal’s Start now prompt.

Run `scout-runner plan --prd ./tasks/prd.json` to check coverage.
Repeat the original run command to reuse saved settings. Use `--no-setup`
to fail on missing policy without prompts. Automatic setup requires an
interactive terminal and pending work.

For setup alone use `scout-runner setup` or its alias `scout-runner init`.
Add `--cwd /path/to/project` to target another workspace. After appending
a story with a unique ID and passes set to false, run
`scout-runner setup --force --prd ./tasks/prd.json` and review scopes and
criterion checks for all open stories before confirming replacement.

### Packaging checks

From the directory containing pyproject.toml, run this offline demonstration.
The combined packaging tests inspect wheel contents and install into temporary
environments outside the source tree. The admission test uses local stand-ins
to exercise failed verification, repair and recovery.

```sh
uv build --wheel
uv run --locked pytest -q tests/ai_factory/packaging tests/scout_runner/test_policy.py
```

For a project with the combined wheel installed, run
`factory equip install --pack engineering --scope project` from its root.
Save these three files there. Runner binds criteria by position. Keep the
gate lists aligned when editing the plan.

**plan.json**

```json
{"name":"App","userStories":[{"id":"US-001","title":"Pricing","description":"Check prices","priority":1,"passes":false,"acceptanceCriteria":["Pricing tests pass","Types check"]}]}
```

**runner.toml**

```toml
version = 1
provider = "codex"
workers = 1
max_turns = 3
timeout_seconds = 1200
run_timeout_seconds = 5400
skills = ["runner-story"]

[verification]
policy = "verification.toml"
profile = "backend"
review = "advisory"

[repositories]
app = "."

[providers.codex]
executable = "codex"

[providers.claude]
executable = "claude"

[providers.dsh]
executable = "dsh"

[stories.US-001]
editable = ["src/pricing/", "tests/pricing/"]
providers = ["codex", "dsh", "claude"]
criteria = [["pricing-regression"], ["typecheck"]]
```

**verification.toml**

```toml
schema_version = 1
[profiles.backend.repositories.app]
[[profiles.backend.steps]]
id = "pricing-regression"
scope = "repository"
repository = "app"
argv = ["pytest"]
[[profiles.backend.steps]]
id = "typecheck"
scope = "repository"
repository = "app"
argv = ["mypy"]
```

Install pytest and mypy on the project PATH and configure mypy targets.
Check coverage before launching a provider.

```sh
scout-runner validate plan.json --config runner.toml --json
scout-runner plan plan.json --config runner.toml
```

### Optional live qualification

All versions of each provider below are **unqualified**. For each row,
record the exact executable version, OS, doctor result, exit status and
run ID. Set provider in runner.toml to the row name and run
`scout-runner doctor --provider NAME --config runner.toml --json`.
Doctor checks command support. With an authorized account in a disposable
workspace, run `scout-runner run plan.json --config runner.toml` and
verify the recorded outcome against Scout evidence.

| Provider | Protocol | Exercise |
| --- | --- | --- |
| codex | exec --json --sandbox | Successful edit and gate receipt |
| claude | -p --output-format stream-json --verbose | Failed gate then repair |
| dsh | --profile headless --json | Cancellation and process shutdown |

Factory supplies pinned skills. Providers edit files and propose outcomes.
Runner controls scheduling, scope checks, budgets and journal decisions.
Scout owns checkpoints, gate execution and receipt validation against live
bytes. Only run trusted verification commands. Advisory review provides
feedback. A provider success message alone cannot accept a story.

Use the returned UUID as RUN in the same journal environment. After a
failure inspect the gate output and resolve the cause within scope. Resume
only when eligible. An uncertain launch can require investigation.
The optional Textual UI supports Enter for details and Escape to return.

```sh
scout-runner status RUN
scout-runner inspect RUN US-001
scout-runner report RUN --json
scout-runner export RUN --out evidence.json
scout-runner tui RUN
scout-runner cancel RUN
scout-runner resume RUN
```

For detached execution add --managed-worktree to run. For multiple
workspaces use `scout-runner batch manifest.json --workers 2`.

### Reviewing the queue and provider prompt

Interactive Textual runs wait for **s** before creating the controller. Press
**q** to leave the preview without launching work. Headless, JSON and batch
runs keep their automatic behavior. During a run, **O** shows each iteration's
rendered instructions and redacted JSON stdin. Press **o** to cycle views.
Output includes agent messages, commands, bounded command results and file
changes. The journal keeps the latest 256 provider fragments per launch.
The story header sums input, output and total tokens across attempts. Press
**v** for individual iterations or **d** for run totals. Counts update when the
provider reports them. For Codex, Runner also reads cumulative token counts
from the matching local exec session under `$CODEX_HOME/sessions` (default
`~/.codex/sessions`). If unavailable, counts may arrive only at turn end. Partial totals omit missing
reports. Claude’s separate cache reads and writes count toward the total.
Codex cached input is already included. JSON status exposes `story_tokens`.
Treat journals as sensitive because prompts include skill text and task data.

Runner adapts the Ralph TUI JSON tracker template for Factory. To customize it,
copy [json.hbs](src/scout_runner/json.hbs) to
`.evidence-scout/scout-runner/templates/json.hbs` in the workspace or
`~/.config/scout-runner/templates/json.hbs` globally. Workspace takes priority.
The renderer supports the bundled variables, comments and `#if` with optional
`else`. Project context comes from the plan name and description. Recent progress
lists inherited and accepted stories. Scout supplies gate mappings, policy
constraints, skills and repair evidence separately in the same JSON packet.
Only Scout verification can accept a story.

### Terminal recovery and keyboard reference

Run `scout-runner run plan.json --config runner.toml --iterations 1` to
limit the whole queue to one provider launch. Zero means unlimited.
Repairs consume additional iterations for the same story.

In the preview or live queue, use **+** and **-** to change the limit by ten.
Press **i** to enter an exact total, **Enter** to save or **Esc** to cancel.
With an unlimited budget, either adjustment opens the editor first. The limit
cannot drop below the number of launches already reserved. Live changes persist
in the run journal, including while paused. Editing the preview leaves the
policy file unchanged and waits for **s** to start.

Press **p** to pause. The controller
suspends its local provider or verification process group and shows **⏸ Paused**.
Press **p** again to continue the same process. Between stories the controller
may exit at a checkpoint. In that case review the resume prompt and press **y**.
Remote inference already submitted can finish while local work is suspended.
The run clock, story duration and dashboard count agent runtime only. Pauses,
verification and gaps between attempts are excluded, including after reattaching.
Start and end timestamps still show local wall time. Wall-clock deadlines still
apply. Keep the controller running during a live pause.

Use `scout-runner resume RUN --preview` to inspect the pending action.
For an exhausted run use `scout-runner budget RUN +10 --delivery 00000000-0000-4000-8000-000000000001`.
Reuse that UUID for retries of this adjustment. Check status before
running `scout-runner resume RUN` because extension can continue work
automatically. A pending pause can require another resume after it settles.

| Keys | Queue action |
| --- | --- |
| ↑ ↓ Enter Esc | Select, open details, go back |
| v h d r ? | Toggle iterations, toggle closed stories, dashboard, refresh, help |
| o O t T | Cycle, prompt, trace, tree |
| f a comma | Failed checks, agent/model, settings |
| + - i | Add ten iterations, subtract ten, set the exact limit |
| p s | Pause/resume, recover |
| q | Detach. Reattach with `scout-runner tui RUN` |
| c or Ctrl+C, then y or n | Request cancellation and confirm or decline |

`scout-runner batch manifest.json` runs one workspace at a time in manifest
order. Failure stops dispatch unless you pass `--continue-on-failure`.
Use `scout-runner batch manifest.json --resume` with the same manifest
to reuse recorded child IDs and skip completed jobs. In the read-only
`scout-runner tui --batch manifest.json` viewer use brackets or
Ctrl+Shift+Tab and Ctrl+Tab to cycle repositories, or 1–9 to jump.

Reproduce the offline gate failure and repair with
`uv run --locked pytest -q tests/scout_runner/test_policy.py -k terminal`.

## Migrating local stores

Stop writers and back up the source. Move each entire store to an absent
destination after creating its parent. Keep SQLite sidecars with the database.

| Source | Destination |
| --- | --- |
| Workspace or home `.code-scout` | Same scope `.evidence-scout/code-scout` |
| Workspace `.factory` (only intent.json, skills.selection.json, skills.lock.json and architecture) | Workspace `.evidence-scout/factory` |
| `~/.local/state/scout-runner/<workspace-hash>` | `~/.evidence-scout/scout-runner/<workspace-hash>` |

Preserve the exact workspace hash. Leave unrelated Factory files in place.
If both locations contain state, back up both and restore one complete store
before restarting. Explicit CODE_SCOUT_HOME and Runner roots take precedence.

## Shared storage

Each tool owns its directory. Keep private state outside version control.

```text
<workspace>/.evidence-scout/
    code-scout/
    factory/
    review-scout/
    scout-runner/
~/.evidence-scout/
    code-scout/
    scout-runner/<SHA-256 of resolved workspace path>/
```

Explicit store paths override defaults. Ordinary workspace reads create only the
calling tool's folder under the shared parent. Empty folders supply no config,
index or journal. Help creates nothing. Reads can use legacy paths until migration.
Stop writers and preview migration with
`python -m scout_core.migration --workspace .`, then repeat with `--apply`.
Keep the reported originals for rollback.

New Runner journals live in the resolved workspace. Home supplies global
config.toml defaults for each tool. Per key, built-ins < home < workspace <
explicit config < mapped environment < CLI (where supported).

```text
.evidence-scout/
    scout-runner/runs/<journal-uuid>/
        journal.sqlite
        verification/runs/<verification-id>/
    code-scout/verification/    # standalone checks
```

Start directly with `scout-runner run plan.json` in an interactive terminal
or attach with `scout-runner tui <journal-uuid>`. For example, US-01 attempt
1 can fail and attempt 2 pass. Inspect the accepted receipt's verification
ID for the final gate and the recorded attempt for its launch trace.
Historical journals may lack trace details. Stop writers, preview with
`scout-runner migrate-run <journal-uuid>`, then run
`scout-runner migrate-run <journal-uuid> --apply` to copy the journal.
Legacy evidence stays in its original store.

Indexes can contain source text. Track shared config.toml and scan config.yaml
without credentials. Ignore generated files selectively in .gitignore:

```gitignore
/.evidence-scout/scout-runner/runs/
/.evidence-scout/code-scout/verification/
/.evidence-scout/code-scout/code-scout.db*
/.evidence-scout/code-scout/graphify-out/
/.evidence-scout/*/cache/
/.evidence-scout/*/logs/
/.evidence-scout/*/locks/
/.evidence-scout/*/trajectories/
```
Keep home state private even when sharing a checkout. CODE_SCOUT_HOME and
explicit Runner roots can relocate sensitive data.
Home Runner partitions hold legacy history.

For workspace rollback stop all writers and set originals to the reported
Originals directory. Run only the lines for migrated tools from the repository
root with vacant .saved destinations and the legacy directories present.

```sh
mv .evidence-scout/code-scout .code-scout.saved && mv -n "${originals:?}/code-scout/"* .code-scout/
mv .evidence-scout/factory .factory.saved && mv -n "${originals:?}/factory/"* .factory/
```

For a migrated Runner partition set id to the hash shown above and restore
the private backup before launching the previous version.

```sh
mv ~/.evidence-scout/scout-runner/"${id:?}" ~/.evidence-scout/scout-runner/"${id:?}".saved &&
  mv ~/.local/state/scout-runner/"${id:?}".backup ~/.local/state/scout-runner/"${id:?}"
```

### Folder model preferences

Code Scout home config.toml owns model definitions, credentials, endpoints and
profile aliases. In the workspace, .evidence-scout/code-scout/config.toml
selects the fast analysis profile with `profile = "reasoning"` and supports
`engines.fast.max_turns`. Use --model-profile to override selection.
.evidence-scout/review-scout/config.toml overrides Review Scout home config.toml
for profile (used with --llm), timeout_seconds and max_characters (context).
--profile and --max-characters take priority. Scan config.yaml owns scan settings.

### Sharing defaults across repositories

| Home file | Workspace file | Allowed workspace keys |
|---|---|---|
| ~/.evidence-scout/code-scout/config.toml | .evidence-scout/code-scout/config.toml | profile, engines.fast.max_turns |
| ~/.evidence-scout/review-scout/config.toml | .evidence-scout/review-scout/config.toml | profile, timeout_seconds, max_characters |
| ~/.evidence-scout/factory/config.toml | .evidence-scout/factory/config.toml | exclude, dependencies_format |
| ~/.evidence-scout/scout-runner/config.toml | .evidence-scout/scout-runner/config.toml | iterations, timeout_seconds, agent, model, variant |

Each key wins independently, in increasing priority from built-ins through home,
workspace, explicit configuration file, mapped environment variables and CLI
flags. Use the explicit project path where supported, or the current directory
by default. Runner uses the working directory even with an absolute plan path.
Batch jobs select their own workspace relative to the batch file.
Keep secrets, endpoints, profile definitions, provider commands, verification
policy, hard caps, asset paths, output and journal locations in trusted settings.
Folder selections must use approved providers and models.

In ~/.evidence-scout/scout-runner/config.toml set

```toml
iterations = 70
timeout_seconds = 600
```

In the first repository's .evidence-scout/scout-runner/config.toml set

```toml
iterations = 20
```

From outside the repository run
`(cd "$repo" && scout-runner plan plan.json --config runner.toml --json)`.
Inspect iterations and sources.iterations for the limit and its origin.
Other keys inherit independently. Omit timeout_seconds in runner.toml to
inherit 600 seconds. Add --iterations 10 for one invocation. Delete the
folder iterations line or remove that single-setting file to restore 70.

### Commercial evidence handoff

Run from implementation/evidence-scout with a local file.

```sh
echo '{"schemaVersion":1,"accountId":"sample-001","runId":"run-1","offerId":"quote-intake","payload":{"notes":"Synthetic enquiry"}}' > sample-input.json
.venv/bin/python -m ai_factory.skills.skill_tools commercial validate --run-id run-1 sample-input.json
```

IDs use 1–128 ASCII letters, digits, underscores or hyphens. Supply nonblank notes and an optional public source label (string or null). Stdout includes the computed source and a versioned fingerprint for ready inputs. Missing required fields block processing. Blocked and invalid results exit nonzero. Keep drafts in separate files.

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

For unattended use run `factory setup --all --dry-run --json`, then remove
`--dry-run` to apply. JSON and Runner draft input require `--all`.
