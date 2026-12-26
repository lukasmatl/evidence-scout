# Migration manifest

## Source identity and destination

- Scout archive: `Evidence-Scout-Research/repos/evidence-scout`, verified
  clean at Git commit `3dafc56edb997de63092572bef0b0426820b3c3b`.
- Factory archive: `Evidence-Scout-Research/repos/ai-factory`, local
  SHA-256 fingerprint
  `b05a38810cd242d89c7a59926f3fbc0726e2850fc431e7bb463a79812b340a5a`.
  Reproduced using the read-only inventory function in
  `research/evidence/US-051/inventory.py` (487 paths, no errors).
  Historical Git HEAD is unavailable.
- Original target: `implementation/evidence-scout/members/factory` in an isolated
  clone of the Scout pin. Both archived sources are read-only inputs.
- Decision evidence: `simplified-review/DECISION.md`, `NEXT.json`, and
  research reports L1, P2 and Z2 in the enclosing study.

The current Factory source is `src/ai_factory` and its independent build
metadata and lock are in `packaging/factory`. Tests and fixtures live in
`tests/ai_factory` and guides in `docs/ai_factory`. Historical inventory paths below
refer to their original locations at the time of capture.

## Planned setup scope

Characterize and port `assess`, `design plan`, `init plan/apply/recover`,
`equip plan/apply/recover/reverse`, and maintenance commands
`status`, `doctor`, `update`, `remove`, `rollback` as required.
Qualify only necessary helper commands and use Scout's public CLI.
Command contracts originate in `apps/cli/src/registry.ts`.

Expected asset inputs come from Factory's `assets/` (skills/catalog,
templates, agents, profiles, prompts, schemas, references, licenses, and
manifest) and relevant setup scripts in those sources and
`packages/tooling/`. Consult `packages/tooling/src/build/stage.mts`
for staging and license materialization. Check pins and provenance before
packaging assets. Preserve the existing TypeScript implementation for
parity and rollback.

The runner, synthetic batch/freeze/release and provider workflow are out
of scope. The initial packaging story established the member and smoke test.
The setup qualification disposition is recorded below.

## Local gates

Run from the repository root:

```sh
scripts/factory.sh run factory --help
scripts/factory.sh test -q
scripts/factory.sh lint
```

Run `uv run --locked code-scout --help` independently from the repository root.

## US-004 staged assets and redistribution status

The member's `src/ai_factory/assets/` contains the 165 authored files from the
verified Factory archive manifest. The source manifest SHA-256 is
`562763a852090bb3e843efaea1409d5a7e053ccd8fe3832d60da867d46df00b1`.
Factory stores one pinned LStack license. Equip plans bind its digest to each
selected upstream bundle and publication writes it as `LICENSE.txt`. The ten
Code Scout bundles and the AI Factory operator have local provenance and
unresolved license review. The manifest digest lives in `ai_factory.resources.asset_store`.

The catalog records approved MIT provenance for 67 Colibri LStack skills.
OFS revision and license, artifact schema license, shared skill license,
dependency attribution hashes, and third-party notices are retained verbatim.
The archive does not establish a general Factory redistribution grant.
The Factory-specific Command Center design bundle is outside the LStack
catalog, and the Factory agents, profiles, prompts, templates and other
Factory-authored material lack a confirmed redistribution grant. Public
release of this wheel is blocked pending rights review. The wheel is marked
`Private :: Do Not Upload` and the release gate
`python -m ai_factory.asset_store --release-check` exits nonzero. Local builds
and installation are for migration verification.

There are no script files among the pinned assets. The catalog and helper
reference point to `packages/core/dist/skill-tools.js`, a generated TypeScript
entry point backed by `packages/core/src/skill-tools.ts` and
`packages/core/src/skills/skill-tools.ts`. Preserve these references for
migration provenance. Their executable port and prerequisite handling belong
to the helper implementation stories. No Node dependency trees, generated
provider metadata, caches or compiled TypeScript are included.

Verify an installed asset set with `python -m ai_factory.asset_store`.
This command checks the staged manifest identity, path safety, file type and
byte digests before returning success. Consumers can use `verify_assets()`
to obtain verified bytes without relying on the current working directory.

## US-022 independent runtime closure

The base wheels are `code-scout==0.1.0` and `ai-factory==0.1.0`, with
entry points `code-scout = code_scout.commands.cli:app` and
`factory = ai_factory.cli:main`. On Python 3.12 the Factory locked runtime
closure is:

| Distribution | Version | Installed license expression |
| --- | --- | --- |
| attrs | 26.1.0 | MIT |
| jsonschema | 4.26.0 | MIT |
| jsonschema-specifications | 2025.9.1 | MIT |
| referencing | 0.37.0 | MIT |
| rpds-py | 2026.9.1 | MIT |
| typing-extensions | 4.16.0 | PSF-2.0 |

These are the installed wheel metadata declarations, with license files
retained in their distribution metadata. The typing-extensions dependency is
conditional on Python below 3.13. Scout declares no base runtime dependency.
Neither project declares a distribution-level dependency on the other.
Neither project wheel declares a general license expression. Factory's
asset provenance and outstanding redistribution review are described above.
The coexistence test prints the installed distribution inventory, dependency
declarations, license paths and isolated import locations.

## US-023 setup qualification and cutover disposition

**Cutover is held.** Keep the existing TypeScript installation selected for
existing TypeScript workspaces. Python fixture-only provisioning remains
available in disposable workspaces. The qualification exercised both runtime
versions using separate synthetic inputs and separately sealed approvals.
No production approval authority or provider dispatch was established.

### Lifecycle replay

From the repository root, with the retained Node distribution and an
independently installed Python Factory available, use absolute paths:

```sh
python3 tests/ai_factory/fixtures/baseline/replay.py OLD_DIST NODE /tmp/ts-qualification --qualify
python3 tests/ai_factory/fixtures/baseline/replay.py OLD_DIST NODE /tmp/py-qualification \
  --python-factory PYTHON_ENV/bin/factory --qualify
python3 tests/ai_factory/fixtures/baseline/compare_lifecycle.py /tmp/ts-qualification /tmp/py-qualification
```

The December 23 replay used Node 24.17.0, `@factory/cli` 0.1.0 and the
disposable Python 3.12.13 wheel environment (`ai-factory` 0.1.0).
The member lock checked offline; the new wheel SHA-256 was
`25d696901f5d6d0618729086d1b2a06e1566c96d9dce9aa7a3716f01b881e072`.
The wheel was installed over the six locked dependencies in a fresh virtual
environment and `uv pip check` reported all seven distributions compatible.
The installed wheel verified all 232 Factory asset pins. The release-check
returned exit 2 for unresolved Factory-authored redistribution rights.
The member development environment replay produced the same contract gaps.
Raw command streams, normalized contracts, file byte/mode images and the
comparison report are retained under `tests/ai_factory/fixtures/qualification/`.
The runtime.json in each capture identifies the retained Node reference;
the Python run used its own executable and module helpers. The prior
TypeScript distribution was copied and checked for external links. Its
374 staged CLI/core and asset hashes were rechecked against
`research/evidence/US-053/runtime.json`, with zero mismatches.
The read-only Factory inventory again yielded 487 paths and the source
fingerprint above. Scout's checked-out tracked scope, root manifest and lock
match the pin and archive. Root `pyproject.toml` SHA-256 is
`1d5ca3563339f1e07f520dd1e73e2f52e61e5512c006e3a501be14017fbf04a7` and
root `uv.lock` SHA-256 is
`162d2008b296c5e1c37c2a3a33ebfcaeb228dfaf380b6fd6491e87b4e3cec1c5`.
No archived file or global executable was changed.

| Lifecycle observation | TypeScript | Python |
| --- | --- | --- |
| Fresh init approval, interruption, recovery, repeat | 26 writes, exits 5/0/0 | Same paths, explicit modes |
| Equip interruption, recovery, repeat | 14 file writes, exits 5/0/0 | 14 files and 13 directories, same exits |
| Customized update interruption and resume | 1 + 4 writes, exits 5/0 | Same paths and exits |
| Update rollback | 5 writes, exit 0 | Same paths, exit 0 |
| Skill remove and rollback | 3 deletes, 3 creates, exits 0/0 | Same paths and exits |
| Status after completed rollbacks and owner edit | 3 | 5, restored runs reported incomplete |
| Equip reverse after remove and rollback | 14 deletes, exit 0 | 0 writes, exit 5, `journal-conflict` |

Each maintenance change's approved before/after hashes and modes matched
its observed files in its own runtime. The comparison also checks the
approved and observed write paths and hashes, including the combined
interrupted/resumed update writes. The two initial center file image sets
match except for the assessment and scope digest fields in `design.json`,
which independently bind each fixture's workspace identity. Equip file
payloads and modes match. Maintenance's design hashes differ for the same
scope-binding reason. Private journals differ by design and carry independent
run identities. Both runs retained the exact owner notes (0640) and checkout
files, and declared fixture scripts were never executed. The TypeScript
replay matches all previously frozen normalized baseline observations.

The supported setup slice comprises `assess`, `design plan`, `init plan/apply/recover`,
`equip plan/apply/recover/reverse`, `status`, `doctor --offline`, `update`,
`remove`, and `rollback`, plus the prerequisite checks and four module helper
commands described in README.md. Planning and inspection are read-only.
Fixture-only write approval, explicit mode and directory receipts, private
journal layouts, conservative recovery refusal, and disabled dispatch are
intentional contract differences. The interruption diagnostic for Python's
update is `update-recovery-required` where TypeScript uses `update-interrupted`;
Python also omits the unqualified-check diagnostic while its maintenance
journal is pending. Both hold at exit 5. The final reversal and restored-journal
status gaps above require resolution before a Python switch. Preserve exact
receipt identity and user bytes when qualifying reversal across maintenance
rollback. For example, the captured original equip receipt for factory-story
SKILL.md has inode 438211561, whereas the remove rollback receipt binds inode
438211810 on the same device, with identical file SHA-256 and mode. The
Python reversal left the entire captured center image unchanged. Do not ignore a receipt mismatch to force parity.

### Reversible PATH selection

The existing executable is retained at the Node installation's `bin/factory`
symlink to `ai-factory/runtime-N2TZoc/distribution/apps/cli/dist/index.js`.
For the disposable Python replay, while update was interrupted, the test
selected the Python environment first on PATH, then selected the copied
TypeScript executable by restoring the Node-only PATH. Both help invocations
succeeded. The legacy status probe returned 5 with missing ownership,
conflicted equip and skill-collision diagnostics. After reselecting Python,
its status probe returned 5 with `update-recovery-required`. Both exact
status streams and selected executable paths are in `python/cutover.json`
under the qualification fixtures. A snapshot
of the entire workspace, including private receipts, remained byte- and
mode-identical across the switch. Recovery subsequently used the original
Python issuer and journal. This establishes executable selection, retention and a read-only hold in
both runtimes. Legacy status could not recognize Python ownership, so legacy
writes remain unqualified.

For an actual transition, retain both installation directories and their
exact manifests, record `command -v factory`, and save the original PATH.
Use dedicated workspaces for qualification. An exit 5 or ambiguous journal
holds all writes. Restore the original PATH to select the previous executable;
leave the held workspace alone until the runtime that created its journal
can reconcile it with the original approval. Legacy runtime writes to a
Python-managed workspace, or vice versa, require independent ownership and
journal compatibility qualification. Avoid removing either runtime or
recreating managed paths as part of switching executables.

### Qualification remaining

- Resolve completed rollback status reporting and verify equip reversal
  after remove/rollback using the original ownership receipts. Re-run the
  complete lifecycle with no unexplained exit or write differences.
- Qualify legacy/Python ownership and pending-journal interoperability on
  disposable copies before considering a switch for existing user data.
- Resolve the five existing Scout pin fixture/documentation test failures
  through a separately reviewed Scout baseline change. All five failures were
  reproduced in a disposable `git archive` of the exact Scout pin; the root
  suite returned 1002 passed, 25 skipped and 5 failed. Tracked Python Ruff
  passed. Preserve Scout's
  existing native receipt and failure semantics.
- Establish authenticated production approval and separately qualify the
  existing skill helper call sites, discovery and actual installed tool
  versions. Keep dispatch disabled pending that qualification.
- Package coexistence and all 232 staged assets were qualified in US-022.
  The dependency/license inventory above stands; public redistribution
  remains held pending rights review of the Factory-authored material.

The Python setup rewrite ends with this qualification. Real application task
pilot and any architecture extension require separate work.

The full locked Factory suite passed (261 tests, 721.95 seconds) and the
locked Factory Ruff check passed. The lifecycle comparison was reproduced
from the saved captures. The Scout root result and cutover holds above
remain the qualification disposition.

## US-024 JSON and TypeScript cleanup inventory (2026-12-23)

Scope is the target monorepo, including new Factory files. Enumerate with
`git ls-files --cached --others --exclude-standard` and independently walk
the tree excluding `.git`, `.venv`, `__pycache__`, `.pytest_cache`,
`.ruff_cache` and dependency caches. There are 43 JSON paths (10 Scout,
33 Factory), six TypeScript fixture sources, and no project-owned JavaScript
build output or Node lockfile. The independent filesystem check returned the
same 49 paths, with no additional ignored JSON or TypeScript source and no
files in build/dist directories. Wheel contents are checked separately.
Paths below are relative to the target root. Decisions apply to data and
its contract. Fixture data can be moved into temporary project generation
in US-025. Remove identifies a candidate for US-026. Investigate means
retain until the named uncertainty is resolved. No asset is deleted in this
story. The resulting decisions are 36 Keep, six Remove, and one Investigate.
Each SHA-256 is over the current file bytes.

| JSON path | Decision | Consumer or external contract and evidence | SHA-256 |
| --- | --- | --- | --- |
| `members/factory/src/ai_factory/assets/agents/site-reviewer/agent.json` | Keep | `site-ts.json` names both. `equip_plan.pinned_profile` computes `assets/agents/{agent}/agent.json`, parses role/stages/candidate writes and binds bytes in profile digest. | `395c074566a1e2829a10b7b8bd67d8f8f8b1713b3edc42096c4e1d495a69da60` |
| `members/factory/src/ai_factory/assets/agents/site-worker/agent.json` | Keep | `site-ts.json` names both. `equip_plan.pinned_profile` computes `assets/agents/{agent}/agent.json`, parses role/stages/candidate writes and binds bytes in profile digest. | `8961a020ecff9cede835610134c3422c775f992237d511a175cbbf2506473079` |
| `members/factory/src/ai_factory/assets/licenses/bootstrap-attribution.json` | Keep | OFS pinned revision and license path, historical dependency notice digests. Archived tooling `assets/consumer-report.mts:70` declares distribution attribution contract. Retain provenance even with Python-only builds. | `b1b10db0e79248424dc734e8145c02c8f09da8f21b2dda8c6129c55c96308535` |
| `members/factory/src/ai_factory/assets/manifest.json` | Keep | `asset_store.py:13–14,55–82` reads manifest, verifies fixed SHA-256 and every path digest. Wheel validation and fail-closed tests in `test_assets.py`. | `6cca183677c5a85f735dae2580104b1b24f370dd1a18df48f46d9ead70dd306a` |
| `members/factory/src/ai_factory/assets/profiles/site-ts.json` | Keep | `equip_plan.pinned_profile` computes `assets/profiles/{profile_id}.json`, checks agents/tools/gates and includes digest. Inspection uses site-ts, equip tests exercise profile. | `8788f9a8b2078e4cdf1964e435109dfa3aa2ab8aeba9de08d648ba3ac16d42b6` |
| `members/factory/src/ai_factory/assets/schemas/artifact-v1.schema.json` | Keep | `skill_artifacts.py:12,56` loads verified schema for jsonschema validation. Catalog resource for skills, `references/skill-helpers.md` links it. `test_assets.py:146` probes installed schema corruption. | `1081e2fcb3c8abff7a512cc4a03afc8e821f3352d7c8bc4e6e084884696d00af` |
| `members/factory/src/ai_factory/assets/schemas/ofs/automation.schema.json` | Remove | Legacy `scaffold-schemas.ts` registers and compiles these kinds, each references common. Python fixed init scaffold emits no corresponding document, no retained schema references these entry schemas, and catalog lists no such resource. Archive foundation guide documents the legacy distribution. No Python setup or helper contract requires these six entry schemas. Retain them in the separate legacy distribution. | `e292e3958712fbc5650ffd18fb6f52c989632c4c3afef52f38152f685c688ef8` |
| `members/factory/src/ai_factory/assets/schemas/ofs/benchmark-suite.schema.json` | Remove | Legacy `scaffold-schemas.ts` registers and compiles these kinds, each references common. Python fixed init scaffold emits no corresponding document, no retained schema references these entry schemas, and catalog lists no such resource. Archive foundation guide documents the legacy distribution. No Python setup or helper contract requires these six entry schemas. Retain them in the separate legacy distribution. | `ef4b29f21bce74b49e14ec7ce99810e2ac2a72672034926edb502370004748ac` |
| `members/factory/src/ai_factory/assets/schemas/ofs/benchmark-task.schema.json` | Remove | Legacy `scaffold-schemas.ts` registers and compiles these kinds, each references common. Python fixed init scaffold emits no corresponding document, no retained schema references these entry schemas, and catalog lists no such resource. Archive foundation guide documents the legacy distribution. No Python setup or helper contract requires these six entry schemas. Retain them in the separate legacy distribution. | `1f8dc601132dfc98ed430d9947306998ddb8ba9ba062d7cd6c53d5f197fa6bde` |
| `members/factory/src/ai_factory/assets/schemas/ofs/common.schema.json` | Keep | Relative `$ref` target for every other OFS schema (including factory and worker). Shared definitions required for independent validation. | `77ca7b0d4ea893adf5a063f88fcd2f35a5eb89abc5cca7331c205d61db6ea2eb` |
| `members/factory/src/ai_factory/assets/schemas/ofs/factory.schema.json` | Keep | Legacy `scaffold/scaffold-schemas.ts` and `scaffold/scaffold-ofs.ts` validate emitted OFS factory/worker configuration. Python init emits equivalent `factory.yaml` and worker front matter, with hand-written `validate_ofs`. External OFS contract and schema reference remain relevant. | `836d74e5044362fec82924f6daa0a4f833989e32b9c1155ccd0ada5a6bc9f055` |
| `members/factory/src/ai_factory/assets/schemas/ofs/runner.schema.json` | Remove | Legacy `scaffold-schemas.ts` registers and compiles these kinds, each references common. Python fixed init scaffold emits no corresponding document, no retained schema references these entry schemas, and catalog lists no such resource. Archive foundation guide documents the legacy distribution. No Python setup or helper contract requires these six entry schemas. Retain them in the separate legacy distribution. | `022657be34568f6f931205b8505e1b5cd6e00926f4a2b6580acc7af7c297b37c` |
| `members/factory/src/ai_factory/assets/schemas/ofs/scorer.schema.json` | Remove | Legacy `scaffold-schemas.ts` registers and compiles these kinds, each references common. Python fixed init scaffold emits no corresponding document, no retained schema references these entry schemas, and catalog lists no such resource. Archive foundation guide documents the legacy distribution. No Python setup or helper contract requires these six entry schemas. Retain them in the separate legacy distribution. | `6af7ccd3c90ae26cfc002a3b8e54a2baf9638fca9b944e77eb78a15b6a1ef23a` |
| `members/factory/src/ai_factory/assets/schemas/ofs/webhook.schema.json` | Remove | Legacy `scaffold-schemas.ts` registers and compiles these kinds, each references common. Python fixed init scaffold emits no corresponding document, no retained schema references these entry schemas, and catalog lists no such resource. Archive foundation guide documents the legacy distribution. No Python setup or helper contract requires these six entry schemas. Retain them in the separate legacy distribution. | `30b497f78f45bdd54e565a8ba82036c3ac34d94c3e5057aca673099ca2e32bae` |
| `members/factory/src/ai_factory/assets/schemas/ofs/worker.schema.json` | Keep | Legacy `scaffold/scaffold-schemas.ts` and `scaffold/scaffold-ofs.ts` validate emitted OFS factory/worker configuration. Python init emits equivalent `factory.yaml` and worker front matter, with hand-written `validate_ofs`. External OFS contract and schema reference remain relevant. | `02e9e1b3ddac777af89c391b5e7acb3e76c97611fd5ea49ef5ddc33855d19a85` |
| `members/factory/src/ai_factory/assets/schemas/r03-extension.schema.json` | Investigate | Legacy `scaffold.ts:90–108` validates Foundation extension and required capability. Python `init_plan.validate_ofs` validates fixed factory/worker mapping and emits no extension. Candidate for removal pending legacy workspace interoperability qualification. | `a61bdf4be99501f12ac17bc8c44cb728aab2418d895f42bcec92983dcbef4a54` |
| `members/factory/src/ai_factory/assets/skills/catalog.json` | Keep | `equip_plan.catalog` validates bundles, resources, notices and dependency closure. `design_catalog.py:151–152` reads it. `equip_publication.py` copies selected verified assets. | `d86dfbe75acd66096f58475dd35f15412cd8624f9df2233c0e424916c0403538` |
| `members/factory/tests/fixtures/baseline/images.json` | Keep | `test_cli`, `test_design`, `test_assessment`, `test_equip_publication`, `test_scope` load exact file images and input bytes. | `71a81b85cc96559e15af7d9f20db85a4dc0555ada6a4a40b77f7fc3904b56da8` |
| `members/factory/tests/fixtures/baseline/normalized.json` | Keep | `test_inspection` and `test_tool_prerequisites` compare normalized contracts. | `de6e5722edcd25cb144ad94fe04cf7faff3e60c920156df94bc9adf8b829b647` |
| `members/factory/tests/fixtures/baseline/raw.json` | Keep | `test_cli`, `test_design`, `test_assessment`, `test_equip_plan`, `test_equip_publication`, `test_scope`, `test_init_plan`, `test_skill_verify`, `test_tool_prerequisites` load frozen streams. | `c3a1cf948203e6f623aa8d8259014e729dcaae5bb2fc3c576ef97584a49107de` |
| `members/factory/tests/fixtures/baseline/runtime.json` | Keep | Baseline README identifies legacy runtime provenance. `replay.py:437` generates it. Capture identity needed for parity. | `53de02374e6f0c88ce3058ffbbade3620584a1686a7d4fc25dfe07bffe17d19a` |
| `members/factory/tests/fixtures/baseline/tickets-images.json` | Keep | `test_skill_tickets.py:102` compares ticket output file bytes. | `c16084649e47a8518e0ef6815fdc764fe493e7870282b5194da36108aaf27183` |
| `members/factory/tests/fixtures/baseline/tickets-normalized.json` | Keep | `test_skill_tickets.py:81` compares normalized packet contract. | `e11bc7a1860d4f5a8c01573646af204204a6214505d3427977df4088c26ea7dc` |
| `members/factory/tests/fixtures/qualification/comparison.json` | Keep | Saved US-023 lifecycle comparison report used for cutover hold and manual review. | `b8907a76103c07b506bed97e1fde8628ee50b1020ed8f23ace5bbc4259812291` |
| `members/factory/tests/fixtures/qualification/python/cutover.json` | Keep | `compare_lifecycle.py:168–175` checks workspace unchanged, help and status exit codes. Replay writes it. | `9eacbed1c295d1377ca0ffada401b3755e8d2cbdc6dc514a1762848422824d6b` |
| `members/factory/tests/fixtures/qualification/python/images.json` | Keep | `compare_lifecycle.py` loads both image sets, validates captures, writes, owner bytes/modes and unchanged checkout. | `15749968a34a8a9fc9f22e9dc4c840dcf90101a34c3af4ae03138c404161210b` |
| `members/factory/tests/fixtures/qualification/python/normalized.json` | Keep | `compare_lifecycle.py` loads both command contract snapshots and compares exits, keys, diagnostics and status. | `52e9a52d69ded54653a63a1403eff662a074f053834c611a432b390c953b6e00` |
| `members/factory/tests/fixtures/qualification/python/raw.json` | Keep | `compare_lifecycle.py` loads both raw command streams for capture verification and approved/observed write comparison. | `48654d70cec8d9d5ce73aff8671f24e03edaca6652bad2f1fbdba0b3d573b662` |
| `members/factory/tests/fixtures/qualification/python/runtime.json` | Keep | `compare_lifecycle.py:176–184` hashes capture identity. Replay emits runtime metadata. Provenance for qualification. | `53de02374e6f0c88ce3058ffbbade3620584a1686a7d4fc25dfe07bffe17d19a` |
| `members/factory/tests/fixtures/qualification/typescript/images.json` | Keep | `compare_lifecycle.py` loads both image sets, validates captures, writes, owner bytes/modes and unchanged checkout. | `2b143c446ce8ca0b2d8abf3d3cad027f4578d6df42a3f669a574253c1876d99c` |
| `members/factory/tests/fixtures/qualification/typescript/normalized.json` | Keep | `compare_lifecycle.py` loads both command contract snapshots and compares exits, keys, diagnostics and status. | `c0c4cc67c541968046fcff43f02190a40ef01a94002bc4a2cc954eb98c33f878` |
| `members/factory/tests/fixtures/qualification/typescript/raw.json` | Keep | `compare_lifecycle.py` loads both raw command streams for capture verification and approved/observed write comparison. | `f5871d90ec3a1dffbad57c6d75fab6b8b72ababfbbd2ccaeba854057f1d16c24` |
| `members/factory/tests/fixtures/qualification/typescript/runtime.json` | Keep | `compare_lifecycle.py:176–184` hashes capture identity. Replay emits runtime metadata. Provenance for qualification. | `53de02374e6f0c88ce3058ffbbade3620584a1686a7d4fc25dfe07bffe17d19a` |
| `tests/fixtures/dede/minimal-graph.json` | Keep | `test_dede_enrichment.py:23` loads the graph fixture for enrichment. | `d18ae1d9185490c3cb73bc787db77900475b2d5af2559f6c74a1c92893a49182` |
| `tests/fixtures/graphify/representative.json` | Keep | `test_graphify.py:321,350` and `test_scan.py:1954,3585` load external Graphify output. | `2cda098741bfb99d5cac7cc4179987d53b75112c4d341391fe6927ac008d1e90` |
| `tests/fixtures/okf-export-gaps/external/openapi/vendor-flight-plan.json` | Keep | Fixture README describes external OpenAPI contract. `extractors/openapi.py:92–116` detects JSON by contents, `test_rebrand_audit.py:41,115` names the path. | `3f0b1adb961667bfa5ace79a9f679d6a4f471f88b5966434724f7530a10a8ec6` |
| `tests/fixtures/okf-export-gaps/frontend/package.json` | Keep | Root workspace and frontend build metadata. `extractors/package_json.py` dispatches by filename. README documents mixed-language export fixture. Preserve inputs if generated in US-025. | `c3b2e1246f1733a1af82c1f5070d2bdfacf022c9919194bf857529a408cf81d2` |
| `tests/fixtures/okf-export-gaps/package.json` | Keep | Root workspace and frontend build metadata. `extractors/package_json.py` dispatches by filename. README documents mixed-language export fixture. Preserve inputs if generated in US-025. | `9a746275d082d4fa025d256b6d054c27630f4407ef6ecafba24cf9c018523c1a` |
| `tests/fixtures/typescript-monorepo/apps/api/package.json` | Keep | Discovery and `extractors/package_json.py:19–21,421–448` recognize these manifests. `test_sample_fixture.py` expects five package files and NestJS/Next.js/turbo hints. Whole-directory readers listed below. | `754bec8aaa5be3a31f0d31dbcdcd2e5c3c2a6c175e9f714a98b929588645833c` |
| `tests/fixtures/typescript-monorepo/apps/web/package.json` | Keep | Discovery and `extractors/package_json.py:19–21,421–448` recognize these manifests. `test_sample_fixture.py` expects five package files and NestJS/Next.js/turbo hints. Whole-directory readers listed below. | `36cb6443ccf3ceef8f37d8386b8f07c3206d478da6d348664f4f09cccc935017` |
| `tests/fixtures/typescript-monorepo/package.json` | Keep | Discovery and `extractors/package_json.py:19–21,421–448` recognize these manifests. `test_sample_fixture.py` expects five package files and NestJS/Next.js/turbo hints. Whole-directory readers listed below. | `aa17f0948ce306a4fd18b1f266457b95e382af43e89c05926ee95fddc5979777` |
| `tests/fixtures/typescript-monorepo/tsconfig.json` | Keep | Discovery and `extractors/package_json.py:19–21,421–448` recognize these manifests. `test_sample_fixture.py` expects five package files and NestJS/Next.js/turbo hints. Whole-directory readers listed below. | `70fa69f0447a06c1f144351496a4a765d122199c6afaab27af8c5d2328599837` |
| `tests/fixtures/typescript-monorepo/turbo.json` | Keep | Discovery and `extractors/package_json.py:19–21,421–448` recognize these manifests. `test_sample_fixture.py` expects five package files and NestJS/Next.js/turbo hints. Whole-directory readers listed below. | `ea014cdbd4bfa3a9ae05b812f83311af392ff848657f451cb4cbfd6788e34e6e` |

### Consumer tracing and cleanup boundaries

- The package reader resolves `Path(__file__).resolve().parent`, including
  from a wheel installation outside the checkout. It authenticates all 232
  manifest pins before any selected asset is parsed. The staged manifest
  SHA-256 is `6cca183677c5a85f735dae2580104b1b24f370dd1a18df48f46d9ead70dd306a`.
  The separate historical `init_plan.FOUNDATION_LOCK` binds the original
  archive manifest and is embedded in approval inputs. A future prune must
  update the staged inventory and digest, verify required-asset failures,
  and review existing plan and receipt compatibility. Manifest membership
  establishes integrity coverage alone.
- `equip_plan.pinned_profile`, `catalog`, `closure`, and `render` resolve
  profile/agent identifiers, stage skills, transitive skill dependencies,
  resource paths and notice paths. Catalog resources contain exactly one
  JSON path, `assets/schemas/artifact-v1.schema.json`. Publication copies
  selected resources from the verified byte map with `skills/` as the
  destination prefix. The profile and agent descriptors contribute to the
  plan digest. Their Node/npm checks describe target workspace tools.
- All eight OFS schemas besides `common` contain relative references to
  `common.schema.json`. No other cross-file reference is present in the
  staged JSON schemas. Their `$schema` identifies Draft 2020-12. The artifact
  schema has no external `$ref` and `skill_artifacts.artifact_validator`
  constructs a local `Draft202012Validator` with `FormatChecker`. The
  archive's `packages/core/src/scaffold/` registers all nine schemas and the R03 extension using Ajv 2020. Python
  `init_plan.validate_ofs` validates its fixed OFS shape directly, without
  Ajv or reading the OFS schema assets. The six other OFS entry schemas
  are removal candidates for the Python wheel because no generated Python
  output, catalog resource, or inbound schema reference requires them. The archive
  foundation guide lists them as legacy distribution assets, and the retained
  Node runtime has its own complete original assets. The R03 extension is
  an investigation candidate because legacy workspace compatibility is held.
  Searching all frozen JSON streams and decoding the base64 file images
  in each `*images.json` capture found no references to these seven schema
  filenames. The saved source manifest and staged wheel remain the
  provenance for their original bytes.
- Keep `assets/licenses/open-factory-spec.txt`, `assets/schemas/license.txt`,
  `assets/licenses/lstack-skill.txt`, `assets/references/lstack-third-party-notices.md`
  and the 67 materialized skill `LICENSE.txt` copies. Catalog validation
  checks shared license bytes, and the attribution JSON records OFS and
  historical third-party identities. The old TypeScript build and licenses
  are traceable in archive `packages/tooling/src/build/stage.mts` and
  `packages/tooling/src/assets/consumer-report.mts`. Python dependency
  declarations and licenses are independently captured in US-022.

### TypeScript files and fixture readers

| Target path | Role and disposition for US-025 |
| --- | --- |
| `tests/fixtures/typescript-monorepo/apps/api/src/users/users.controller.ts` | NestJS HTTP controller, generate equivalent source in temporary fixture. |
| `tests/fixtures/typescript-monorepo/apps/api/src/users/users.module.ts` | NestJS module, preserve imports and graph edges in generated fixture. |
| `tests/fixtures/typescript-monorepo/apps/api/src/users/users.service.ts` | NestJS service, preserve symbol and dependency observations. |
| `tests/fixtures/typescript-monorepo/apps/web/app/api/users/route.ts` | Next.js route, direct reader `test_treesitter_extractor.py:188` checks `/api/users` and producer edge. |
| `tests/fixtures/typescript-monorepo/apps/web/app/users/page.tsx` | Next.js page, preserve JSX/TSX extraction and relative path. |
| `tests/fixtures/okf-export-gaps/frontend/src/api/flightPlans.ts` | Frontend API call, preserve mixed .NET/TypeScript OKF export-gap fixture. |

Whole-directory readers are `tests/test_cli.py:51,344–346`,
`tests/test_e2e.py:17,45`, `tests/test_sample_fixture.py`, and
`tests/test_scan.py:3511–3551`. The incremental scan discovers the fixture
files with `rglob` and compares graph state to a full scan. The direct
route reader is `tests/test_treesitter_extractor.py:170–215`.
`tests/test_rebrand_audit.py` includes the OKF external OpenAPI fixture,
and `tests/fixtures/okf-export-gaps/README.md` documents the example
workspace. A search of tracked and new source, scripts, skills and docs
found no other literal directory-name references (apart from fixture
metadata and the migration inventory). Preserve direct fixture usage by
providing a documented temporary-project entry point when moving sources.

The fixture's root package declares TypeScript ^5.8.0 and turbo ^2.5.0,
with workspaces, build/test/lint scripts and `turbo.json`. The API package
also declares TypeScript ^5.8.0, NestJS, reflect-metadata and rxjs. The web
package has TypeScript ^5.8.0, Next and React. The OKF root and frontend
package declare TypeScript 5.5.4, and the frontend uses `tsc --noEmit` and
TanStack React Query. These are fixture input metadata, with no checked-in
Node build scripts or lockfiles for either Python package. Both projects
build via Hatchling. Scout's optional `tree-sitter-typescript` grammar in
`pyproject.toml` and `uv.lock`, the TypeScript/TSX parsers in
`extractors/typescript.py` and `extractors/treesitter.py`, language
classification in discovery, and the external `typescript-language-server`
adapter in `extractors/lsp.py` are supported analysis capabilities. Keep
these and Factory's `site-ts` target profile. The archived Factory build
uses Node 24.17.0, Corepack 0.36.0, Yarn 4.18.1, TypeScript 5.9.3
and @types/node 24.10.1. `packages/core/package.json` additionally declares
Ajv 8.20.0, saxes 6.0.0 and YAML 2.9.1. The root `yarn.lock`,
`tsconfig.base.json`, CLI/core `tsconfig.json` and tooling package scripts
control the legacy compilation and provider metadata generation. `stage.mts`
materializes the distribution. These are archive dependencies, and its generated `packages/core/dist/skill-tools.js`
helper reference is retained for compatibility provenance. Python Factory
uses jsonschema and Python modules instead. No original archive source or
legacy distribution is a cleanup target in this story.

### Comparison baseline

The tab-separated `tests/ai_factory/fixtures/baseline/us024-inventory.tsv` records
source, test and distribution inventory with each path, byte length and
SHA-256. The source rows include all 274 tracked files and new Factory
files present at the start of this story, excluding caches, the inventory
itself and this changing migration document. Wheel rows list each ZIP
member, including metadata and every asset, from the independently built
US-024 coexistence-test wheels. Each JSON wheel path is the corresponding
source row above with `members/factory/src/` stripped. There are 265 Factory
wheel entries, including 233 asset entries (232 pins and manifest) and
17 JSON entries. Scout has 118 wheel entries, no JSON or TypeScript sources.
Factory has no TypeScript sources in its wheel. The wheel SHA-256 values follow.

- `ai_factory-0.1.0-py3-none-any.whl` — `25d696901f5d6d0618729086d1b2a06e1566c96d9dce9aa7a3716f01b881e072`
- `code_scout-0.1.0-py3-none-any.whl` — `4fe7baedd3b8eb57da2d3cfc1ed9f9f46c730d780d41369043d35a6fa38aa8ea`

Compare members by path and bytes. Container timestamps are incidental.
Both wheels declare exactly their original console script mappings
(`factory = ai_factory.cli:main`, `code-scout = code_scout.commands.cli:app`).
Factory's supported dispatch and held commands are in `registry.py`,
`options.py`, and `cli.py`. Exact legacy help and command streams are
captured in `tests/ai_factory/fixtures/baseline/raw.json`. Supported setup entry points
are assess, design plan, init plan/apply/recover, equip plan/apply/recover/reverse,
status, doctor, update, remove and rollback. Prerequisite entry points
are scout/archify/dependency-cruiser require. `python -m ai_factory.skill_tools`
provides require-code-scout, export-tickets, assess-verification and
validate-artifact. `python -m ai_factory.asset_store` verifies installed
assets and `--release-check` reports the rights hold. `test_assets.py`
checks the installed asset set from outside the source tree, including
schema modification returning `pin`. `test_coexistence.py` builds,
installs and tests both independent distributions and their coexistence.

Generated files are captured by relative path, byte image and mode in
`tests/ai_factory/fixtures/baseline/images.json`, `tickets-images.json`, and both
qualification `images.json` files. The latter include the 17 Python
lifecycle snapshots, from original repository through fresh init,
interruption, recovery, equip, update, removal, rollback and attempted
reversal. JSON output contracts include `design.json`, `workspace.json`,
`ownership.json`, `governance/gates.json`, `repositories/web/backlog/tasks.json`,
`equip.site-ts.json` and private `.factory-equip-*/{intent,complete}.json`,
`.factory-update-*/{intent,preview,complete}.json`. Generated init ledgers
are sibling `.factory-init-*` directories with `intent.json` and `complete.json`.
`setup_transaction.py` computes extensionless `receipt-{digest(path)}` JSON
records, and `maintenance.py` computes `receipt-{index}` and `directory-{index}`
records for recovery. These private records are runtime contracts.
`skill_tickets.py`
generates `criterion-map.json` and `prd.json`, consumed by `skill_verify.py`.
`inspection.py` also reads generated check/attempt evidence. These runtime
outputs are stored inside the captured snapshots. Preserve the byte
and mode comparisons and relative paths when restructuring. Replay and
compare instructions and the cutover hold are in US-023 above. Re-running
that `compare_lifecycle.py` command against the two saved qualification
directories reproduced `comparison.json` as an equal JSON object.

Scout baseline was reproduced from the target root with
`uv run --locked --with pytest pytest -q` on 2026-12-23. The run returned 1002 passed,
25 skipped, five failed in 50.64 seconds, matching US-023's isolated Scout
pin results. The following tests failed.

| Test | Baseline failure |
| --- | --- |
| `tests/test_cli.py::test_scan_cli_preserves_representative_fixture_graph_behavior` | CLI returns 1 for the copied sample workspace, which lacks the ignored `.code-scout/config.yaml`. |
| `tests/test_e2e.py::test_e2e_mvp_workflow_against_sample_workspace` | The copied sample lacks `.code-scout/`. |
| `tests/test_sample_fixture.py::test_sample_typescript_monorepo_fixture_exercises_mvp_stack` | Missing `.code-scout/config.yaml`. |
| `tests/test_operations_docs.py::test_packaged_skills_route_search_and_evidence_workflows` | 111 lines versus the 110-line limit. |
| `tests/test_operations_docs.py::test_evidence_doc_documents_prefixed_wrapper_skill_boundary` | Missing `docs/evidence/no-new-preflight-evaluate-evidence-recommend-collection-skills.md`. |

Optional tree-sitter tests account for 22 skips. The other three are
configured live-integration tests. Ruff passed on the pinned tracked
Python files using `git ls-files -z '*.py' | xargs -0 members/factory/.venv/bin/ruff check`.
Preserve the observed baseline and
compare the fixture and extraction assertions in US-025. The pinned root
`pyproject.toml` and `uv.lock` still hash to the US-023 values above, and
`git diff --exit-code 3dafc56edb997de63092572bef0b0426820b3c3b --` confirms
no tracked Scout change. The archived Scout tree remains clean. Read-only
`research/evidence/US-051/inventory.py` inventory of the archived Factory
returned 487 entries, zero errors and its original SHA-256 fingerprint.

The sample test assertions expect 13 files,
five package files, 22 graph edges, two OpenAPI contracts (`GET /users` and
`GET /users/{id}`), one ADR (`docs/adr/0001-use-modular-monorepo.md`),
zero symbols with the default extractors, and language hints JSON, Markdown,
TypeScript, YAML. The direct Next.js route test expects service `service:repo:web`,
contract `contract:repo:http:get:api-users`, and `declares_contract` and
`produces` edges with source file `apps/web/app/api/users/route.ts`. Keep
these assertions and the incremental/full graph comparison when generating
the fixtures. The missing-config baseline failures prevent the three sample
workspace tests from reaching their graph assertions in this checkout.

From `/tmp`, the freshly installed coexistence-test Factory wheel reported
`factory --help` exit 0 (stdout SHA-256
`aef88702d23be02c1bc2f3285e80a2705b24bcc356c11cc9d63369234d217531`),
`python -I -m ai_factory.asset_store` exit 0 with `Verified 232 Factory assets.`,
`--release-check` exit 2 with the unresolved rights diagnostic, and
`python -I -m ai_factory.skill_tools validate-artifact` exit 1 with
`Each history requires at least one revision`. The clean-install test also
intentionally corrupts and removes assets to prove fail-closed behavior.

A second focused Scout baseline used the two optional grammar versions
from the pinned lock, without modifying that lock:

```sh
uv run --locked --with pytest --with tree-sitter==0.26.0 \
  --with tree-sitter-typescript==0.23.2 pytest -q \
  tests/test_extractors_treesitter.py tests/test_treesitter_extractor.py \
  tests/test_scan.py::test_incremental_symbol_harvest_matches_full_scan_graph
```

This returned 14 passed, 20 skipped (other optional language grammars), and
one failed in 1.41 seconds. Both TypeScript/TSX grammar cases and the direct
Next.js route test passed. The optional grammar reveals an existing
incremental/full scan difference in `test_incremental_symbol_harvest_matches_full_scan_graph`.
The two generated SQLite databases in the isolated test workspace recorded
these counts:

| Observation | Full tree-sitter scan | Incremental harvest |
| --- | ---: | ---: |
| Files | 13 | 13 |
| Symbols | 0 | 6 |
| Services | 0 | 1 |
| Contracts | 0 | 1 |
| Edges | 0 | 8 |

Incremental harvesting includes `service:workspace:web` and
`contract:workspace:http:get:api-users`. The full scan has neither.
The test reaches the graph comparison at line 3562 and fails on the
unchanged pinned code. Preserve this observation as a baseline for
US-025 alongside the default 1002/25/5 test result.

The mixed OKF export-gap fixture was also copied to a temporary workspace,
initialized with `code-scout init --workspace <copy>` and scanned with
`code-scout scan --workspace <copy>` using the base Scout environment.
Both commands exited 0. Scan returned 10 files, two package files, five
symbols, one service, two contracts, three concepts, 18 edges and zero
scan warnings. Generated paths were `.code-scout/config.yaml`,
`.code-scout/code-scout.db`, `.code-scout/graphify-out/graph.json`, and
`.code-scout/graphify-out/GRAPH_REPORT.md`. The source fixture was preserved.
The pinned CLI help test (`tests/test_cli.py:116`) excludes the former
`export okf` command. The callable `exporters/output_graph.py:184`
`load_okf_graph` still reads the resolved graph. Its observed export gap
is zero symbol rows with 18 edges that include symbol targets, compared
with five symbol rows in storage. The reader also reported two resolver
conflicts over the service name and description in `docker-compose.yml`.
The following relative paths and contracts anchor the generated fixture.

| Source path | Observation |
| --- | --- |
| `backend/src/FlightPlan.Api/Controllers/FlightPlansController.cs` | Declares POST `/api/flight-plans/optimize` with request and response DTOs `OptimizeFlightPlanRequest` and `OptimizeFlightPlanResponse`. |
| `frontend/src/api/flightPlans.ts` | `optimizeFlightPlan` symbol and `consumes` edge to the POST contract. |
| `external/openapi/vendor-flight-plan.json` | OpenAPI declares GET `/vendor/slots`, `listVendorSlots`, response DTO `VendorSlotList`. |
| `backend/src/FlightPlan.Api/FlightPlan.Api.csproj` | Service `FlightPlan.Api` and assembly/namespace symbols. |

The graph reader's other counts match storage. This is a disposable
baseline probe using the fixture's original bytes and initialized default
configuration.

US-024 verification from `members/factory` completed successfully.
`uv run --locked --group dev pytest -q` returned 261 passed in 755.41
seconds. `uv run --locked --group dev ruff check src tests` passed. The
inventory was checked against the live bytes of all 577 source rows, all
43 JSON decisions and the 232 wheel asset pins plus the manifest. The
Scout pinned files and original archive fingerprints were rechecked.

## US-025 temporary TypeScript targets (2026-12-23)

The US-024 inventory above records the pinned source paths. Those six
TypeScript/TSX files and the seven npm, TypeScript and turbo manifests are
now generated by `tests/project_fixtures.py` in disposable target projects.
The manifests remain extractor inputs with their original dependency and
workspace metadata. The target repository contains no npm build manifests,
Node lockfiles or TypeScript source files. The original OpenAPI, ADR, C#
and other static fixture inputs retain their paths. See the Scout root
[README](../../README.md#sample-target-projects) for direct generation,
initialization and scan commands.

Both generated projects were compared with the pinned Git tree and contain
exactly the same relative paths and bytes (13 monorepo files and 10 mixed
OKF fixture files). Tests that expect a configured sample repository now
create the ignored configuration explicitly in their temporary workspace.
The end-to-end CLI test still initializes the target itself.

The default Scout suite (exact `uv run pytest` and the locked pytest
environment used in US-024) returned 1006 passed, 25 skipped and two
pre-existing documentation failures. All three formerly failing sample
workspace tests now pass. The original default fixture assertions retain
13 discovered files, five package files, 22 edges, two OpenAPI contracts
and the ADR. The direct Next.js route producer edge remains covered.

With tree-sitter 0.26.0 and tree-sitter-typescript 0.23.2, the focused
suite including the sample, CLI and end-to-end fixture tests returned 18 passed, 20
skipped and the same pre-existing incremental/full graph failure. Its
full and incremental graph counts remain 13 files each, with zero and
six symbols, zero and one service, zero and one contract, and zero and
eight edges respectively. The generated monorepo's all-extractor scan
with these grammars reports six symbols, one service, three contracts
and 30 edges.

The original and generated OKF targets were initialized and scanned
through the CLI with the local Graphify executable available. Their
storage counts, discovered relative paths and extensions, contract IDs,
edge endpoints and relations, export warnings and generated relative
paths matched US-024. Both returned 10 files, five symbols, one service,
two contracts, three concepts, 18 edges and zero scan warnings. The
OKF reader still omitted symbol rows and reported two conflict warnings.
The new automated regression test also verifies the deterministic graph
without external Graphify (two symbols and 14 edges in the base
environment, five symbols and 17 edges with the optional grammar).

Both wheels were built and installed independently and together by the
Factory coexistence suite. All 265 Factory and 118 Scout wheel members
matched the US-024 inventory byte-for-byte, and wheel names and installed
records contained no TypeScript source extensions. The complete target
source tree, including new files, was checked for those extensions and
obsolete build manifests. The root manifest and lock remained
byte-identical to the Scout pin. The Scout archive remained clean and
the Factory archive retained its 487-entry fingerprint.

Final Factory verification passed all 261 tests in 676.56 seconds using
the required locked dev-group command. The corresponding Ruff check
passed, as did Scout Python Ruff and formatting checks for the changed
test files. The final repeated tests left all 567 owned files unchanged
from the pre-run snapshot.

## US-026 Factory JSON asset pruning (2026-12-23)

The six US-024 Remove candidates under `assets/schemas/ofs/` were
deleted from the Python package: automation, benchmark-suite,
benchmark-task, runner, scorer and webhook. Their original hashes
remain recorded in the unchanged US-024 inventory. The Python init
planner emits factory configuration and foreman worker front matter,
and validates those shapes directly. The six entry schemas have no
Python runtime consumer, catalog resource or inbound reference from
a retained schema. The separate archived TypeScript runtime supplies
its own complete OFS schema set.

The retained schema and provenance decisions are:

| Asset | Retention evidence |
| --- | --- |
| OFS factory and worker schemas | External contracts for the supported `factory.yaml` and `workers/foreman/worker.md` scaffold outputs. |
| OFS common schema | Both retained OFS entry schemas reference its definitions through relative `$ref` values. |
| R03 extension schema | Legacy Foundation extension validation remains relevant to unresolved workspace interoperability. The US-023 cutover hold continues to apply. |
| Artifact v1 schema | Installed skill artifact validation and catalog resources require it. |
| Site profile, agent JSON and skill catalog | Computed profile/agent selection, resource closure, and setup plan digests require their original bytes. |
| Bootstrap attribution JSON and notices | OFS revision, historical dependency attribution and catalog license checks require these provenance assets. All 67 skill license copies remain. |

The manifest now pins 226 files and its SHA-256 is
`baff2163f2be43adfe8a1da90e0415d9487c3b764e522f829431d05fd695280d`.
The original source-manifest identity (`FOUNDATION_LOCK`) used by
init approval comparisons remains historical. Surviving asset pins
are unchanged. Hatchling's existing `packages = ["src/ai_factory"]`
includes package data directly from the source directory, so deletion
also removes the six wheel entries without a redundant exclusion list
or dependency changes.

A fresh wheel inspection against the US-024 ZIP inventory returned 259
members (227 asset entries, including the manifest, and 11 JSON entries).
Exactly the six intended paths disappeared. Only the manifest, its
verifier digest and wheel RECORD changed among surviving entries.
Schema payload decreased by 25,916 bytes, the manifest by 712 bytes,
and the total uncompressed wheel payload by 27,280 bytes. Wheel SHA-256
was `4c7b7c04dea7cdc2df2f5ae9128a416916f86094a0e88768cf87b3f850f49883`.

The clean-install regression checks the retained schema set, exact
wheel asset bytes, all 226 pins, the existing redistribution hold,
and installed init planning from outside the checkout. The init
plan still includes the factory and foreman outputs. Installed
artifact validation rejects a modified required schema with the
existing pin diagnostic and asset verification rejects a missing
required agent. A separate valid criterion artifact submitted to the
standalone installed skill helper returned exit 0 with its expected
ID, revision and digest. The root Scout project and lock hashes match
the pin, the archived Scout checkout is clean, and the original
Factory inventory still matches its 487-entry fingerprint.

Final locked Factory pytest passed 261 tests in 658.26 seconds.
The required locked Ruff check passed.

## US-027 Repository JSON recheck (2026-12-23)

Reconciled the US-024 inventory against the current Git tracked/untracked
non-ignored paths (excluding deleted paths) and an independent filesystem
walk excluding Git, virtual environments and caches. Both yielded the same
30 JSON files. SHA-256 grouping identified one exact-duplicate group.
Comparison against the historical inventory found no new JSON paths and
only the expected staged asset manifest modification among retained paths.

| Category | US-024 | Start of US-027 | End of US-027 |
| --- | ---: | ---: | ---: |
| Scout test fixtures | 10 | 3 | 3 |
| Factory packaged assets | 17 | 11 | 11 |
| Factory baseline captures | 6 | 6 | 6 |
| Factory qualification captures | 10 | 10 | 10 |
| Total JSON paths | 43 | 30 | 30 |
| JSON bytes | 3,178,449 | 3,150,131 | 3,150,131 |

### Disposition of all remaining paths

Paths in the table are relative to the indicated directory. Each retained
file has an identifiable consumer or provenance contract. The original
US-024 inventory records full paths and historical hashes.

| Directory | File | Disposition and contract |
| --- | --- | --- |
| `tests/fixtures/` | `dede/minimal-graph.json` | Keep. `test_dede_enrichment.py` loads the external graph payload for enrichment. |
| `tests/fixtures/` | `graphify/representative.json` | Keep. `test_graphify.py` and `test_scan.py` load representative external Graphify output, including scan integration. |
| `tests/fixtures/` | `okf-export-gaps/external/openapi/vendor-flight-plan.json` | Keep. `project_fixtures.py` copies the example into a temporary project. OpenAPI extraction detects the content, `test_sample_fixture.py` asserts its relative path and `test_rebrand_audit.py` checks the vendor example boundary. |
| `members/factory/src/ai_factory/assets/` | `agents/site-reviewer/agent.json` | Keep. Computed reviewer path and profile digest in equip planning. |
| Same | `agents/site-worker/agent.json` | Keep. Computed worker path and profile digest in equip planning. |
| Same | `licenses/bootstrap-attribution.json` | Keep. Historical OFS revision and attribution contract. |
| Same | `manifest.json` | Keep. Asset pin verification. US-026 digest is `baff2163f2be43adfe8a1da90e0415d9487c3b764e522f829431d05fd695280d`. |
| Same | `profiles/site-ts.json` | Keep. Profile selection, tools, agent references and approval binding. |
| Same | `schemas/artifact-v1.schema.json` | Keep. Skill artifact validation and catalog resource. |
| Same | `schemas/ofs/common.schema.json` | Keep. Shared `$ref` dependency of both retained OFS entry schemas. |
| Same | `schemas/ofs/factory.schema.json` | Keep. External OFS factory document contract. |
| Same | `schemas/ofs/worker.schema.json` | Keep. External OFS worker front matter contract. |
| Same | `schemas/r03-extension.schema.json` | Retain pending the independent legacy interoperability qualification recorded in US-024 and US-026. |
| Same | `skills/catalog.json` | Keep. Design/equip catalog, closure, resource and notice resolution. |
| `members/factory/tests/fixtures/baseline/` | `images.json` | Keep. Exact published and owner file bytes, modes, recovery and replay assertions. |
| Same | `normalized.json` | Keep. Parameterized baseline collection and contract assertions, including negative exit codes and diagnostics. |
| Same | `raw.json` | Keep. Frozen command streams and golden output comparisons. |
| Same | `runtime.json` | Keep. Reference runtime identity for the standalone baseline capture. |
| Same | `tickets-images.json` | Keep. Exact ticket packet file bytes checked by `test_skill_tickets.py`. |
| Same | `tickets-normalized.json` | Keep. Normalized ticket packet contract checked by `test_skill_tickets.py`. |
| `members/factory/tests/fixtures/qualification/` | `comparison.json` | Keep. Saved cutover disposition and golden lifecycle comparison. |
| Same | `python/cutover.json` | Keep. Workspace immutability and help/status exit evidence. |
| Same | `python/images.json` | Keep. Independent Python lifecycle file images and observed writes. |
| Same | `python/normalized.json` | Keep. Independent Python command contract snapshot. |
| Same | `python/raw.json` | Keep. Independent Python command streams. |
| Same | `python/runtime.json` | Keep. Python qualification capture's legacy reference runtime identity. |
| Same | `typescript/images.json` | Keep. Independent legacy lifecycle file images and observed writes. |
| Same | `typescript/normalized.json` | Keep. Independent legacy command contract snapshot. |
| Same | `typescript/raw.json` | Keep. Independent legacy command streams. |
| Same | `typescript/runtime.json` | Keep. TypeScript qualification capture's reference runtime identity. |

The three `runtime.json` files are identical 62-byte documents (SHA-256
`53de02374e6f0c88ce3058ffbbade3620584a1686a7d4fc25dfe07bffe17d19a`).
`replay.py` writes one in each capture output directory and
`compare_lifecycle.py` reads by directory and records each existing file's
hash in `captureSha256`. A shared link or fallback would couple independent
captures and could obscure a missing capture file. Retaining each path
preserves portable, independently reproducible evidence. Running the
comparison directly on the two saved qualification directories produced
an equal JSON object to the checked-in `comparison.json`, including both
runtime hashes. The 13 absent US-024 paths are exactly the seven generated
manifests in US-025 and six removed OFS schemas in US-026. No further
orphan or path-independent exact duplicate was established.

Root `uv run pytest` collected 1,033 items and returned 1,006 passed,
25 skipped and the two existing documentation failures in 47.87 seconds.
The failure identities match US-025:

- `tests/test_operations_docs.py::test_packaged_skills_route_search_and_evidence_workflows`
- `tests/test_operations_docs.py::test_evidence_doc_documents_prefixed_wrapper_skill_boundary`

The unchanged tests and fixture bytes preserve the negative scenarios,
Graphify and Dede inputs, generated project extraction contracts, and
frozen baseline/golden comparisons. The optional grammar and live endpoint
skips also match US-025. Factory locked Ruff passed.

The root Scout `pyproject.toml` and `uv.lock` match the pinned Git tree and
US-023 SHA-256 values. The archived Scout tree is clean at the same pin,
and the original Factory inventory matches all 487 entries and its
recorded fingerprint with zero errors. No original research or TypeScript
source was edited.

Factory `uv run --locked --group dev pytest -q` passed all 261 tests in
655.40 seconds. Post-test JSON inventory and root manifest/lock rechecks
returned the same paths and hashes. Scout Python Ruff also passed.

## US-032 Final monorepo and package boundary verification (2026-12-23)

### Module and distribution boundaries

The [Factory guide](README.md#module-ownership) maps the complete Factory
module tree, including all 26 original module paths supported as explicit
compatibility exports. The seven new packages are `commands`, `utils`,
`planning`, `initialization`, `equip`, `lifecycle` and `skills`. Their
initializers have no imports. The package root owns the asset store and
compatibility modules. The historical executable helper path
`python -m ai_factory.skill_tools` retains the same usage text as
`python -m ai_factory.skills.skill_tools`. The installed entry point is
`factory = ai_factory.commands.cli:main`.

An AST import review of both runtime source trees found no Python imports
across the two distributions. Resolving absolute and relative imports found
no eager Factory module cycles and no canonical imports from relocated
compatibility paths.
The internal equip reversal and lifecycle inspection/maintenance modules
share private receipt, image and ledger helpers in `setup_transaction`,
and inspection uses `_verify_tree` from equip reversal. These dependencies
are within the Factory distribution and preserve the existing transaction
implementation. A literal search found only the intentionally preserved
helper usage string in canonical code. Each of the 53 Factory non-initializer
modules imported successfully as the first Factory import in a separate
isolated interpreter, in both standalone and combined wheel installations
outside the checkout. The existing compatibility identity test exercises
all 26 relocated modules, including utility imports before command imports.
The deferred inspection/maintenance dependency allows both journal readers
to load independently. Factory communicates with Scout via its public CLI.

Both packages use Hatchling and Python-only distribution dependencies.
The Scout root manifest and lock are unchanged. Neither package has a
required TypeScript build step. The seven temporary project manifests and
six TypeScript/TSX fixture sources removed in US-025 are generated by
`tests/project_fixtures.py`. The Factory asset bundle retains the historical
TypeScript helper references and target-language configuration templates.

### Fresh wheel member reconciliation

Both wheels were built offline from their own project roots. Member bytes
were compared with the immutable US-024 TSV inventory.

| Distribution | US-024 entries | Final entries | Unchanged | Added | Removed | Changed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Code Scout | 118 | 118 | 118 | 0 | 0 | 0 |
| AI Factory | 265 | 292 | 228 | 33 | 6 | 31 |

All Factory Python source paths appeared in the wheel, including each new
subpackage initializer. Its 33 additions comprise the 26 relocated modules
and seven initializers. The six removals are exactly the OFS schema paths
listed in US-026. The 31 changed entries comprise the 26 explicit shims,
asset store and asset manifest, plus distribution METADATA, RECORD and
entry_points.txt. There are 226 retained asset pins and the asset manifest.
The Scout wheel was byte-identical to the US-024 wheel, SHA-256
`4fe7baedd3b8eb57da2d3cfc1ed9f9f46c730d780d41369043d35a6fa38aa8ea`.
The fresh Factory wheel SHA-256 was
`c35340b3912bbda33b4171b0bfea0fda10220a9628b7b8d161aac5fc4c6d3d35`.

### Repository inventory and source preservation

The Git tracked/untracked non-ignored inventory and independent filesystem
walk (excluding Git, virtual environments and caches) both returned 30
JSON paths totaling 3,150,131 bytes. Relative to US-024, all 13 absent paths
are accounted for by US-025 and US-026. No new JSON path appeared and the
asset manifest is the only retained JSON with changed bytes. The three
independent `runtime.json` capture files remain present. No existing
non-ignored `.ts`, `.tsx`, `.mts` or `.cts` source path remains in the target
monorepo. The original source archives were checked separately. Scout is
clean at the pin; the original Factory archive reproduces all 487 entries
and fingerprint `b05a38810cd242d89c7a59926f3fbc0726e2850fc431e7bb463a79812b340a5a`
with zero errors. The target Scout `pyproject.toml` and `uv.lock` agree
byte-for-byte with the pinned Git objects.

### Quality gates

Root `uv run pytest` returned 1,006 passed, 25 skipped and two failures in
46.51 seconds, matching US-025 and US-027. The two failures are the pinned
Scout documentation checks in `tests/test_operations_docs.py` described
above. All three formerly failing sample fixture tests now pass. Root
`ruff check src tests scripts` and the member
`uv run --locked --group dev ruff check src tests` both passed.

### Installed lifecycle replay

The new standalone wheel was installed using the locked dependencies in a
fresh virtual environment. The retained legacy runtime used for PATH
selection was checked against all 374 recorded US-053 file hashes. Running
`replay.py --qualify --python-factory <fresh-env>/bin/factory` with that
runtime and Node 24.17.0 reproduced all 73 normalized command observations
from the frozen Python qualification capture. This includes setup,
interruption, recovery, repeat, update, rollback, removal, reversal refusal,
missing Scout and helper failure cases. All 17 snapshot names matched.
The lifecycle comparator validated approved and observed writes in both
runtimes, reproduced the historical contract and write differences exactly,
and reproduced image difference paths after accounting for the fresh run
IDs in private journal names. Direct comparison against the saved Python
snapshot found identical non-journal paths, bytes and modes, with only
`design.json` differing at `/design/inputs/scope/web` and
`/design/inputs/assessment` because the disposable workspace has a new
identity. The checkout and owner bytes were preserved and PATH selection
left the workspace unchanged. The frozen qualification directories also
reproduced the saved golden comparison including its capture hashes.
The existing legacy interoperability hold therefore remains in effect.
All 73 command exit codes matched the saved Python capture. Among the 36
help, version, invocation-error and helper stream comparisons, stdout
matched byte-for-byte in every case. The two missing-file helper stderr
streams differ only in the newly allocated temporary workspace path.

### Final Factory gate and coexistence result

From `members/factory`, `uv run --locked --group dev pytest -q` completed
with all 262 tests passing in 688.09 seconds. The suite rebuilt both wheels
and installed Scout alone, Factory alone and both in clean environments
outside the checkout. The coexistence test confirmed independent console
entry points, locked dependency metadata, the exact asset inventory and
matching native Scout verification behavior in standalone and combined
installs. It exercised the failed cross-repository gate, successful retry,
stale finish refusal, retained deletion bytes, successful finish and
session completion while preserving the original dirty repository state.
The Factory prerequisite failed with exit 2 without Scout and succeeded
with Scout installed. The installed skill helper tests covered both module
paths, missing input and Scout, ticket preview and approved export,
invalid policy, schema pin corruption, and missing asset refusal. The
post-suite project inventory again returned 30 JSON files with only the
historical asset manifest modification; both pinned Scout files remained
byte-identical.

## US-033 canonical caller migration

All module names in this table are under `ai_factory`. The 26 relocated
root modules remain compatibility exports during this story. Use the
canonical module for new imports and patch targets.

| Previous module | Canonical owner | Root module contract |
| --- | --- | --- |
| `__init__` | `__init__` | Package initializer |
| `assessment` | `planning.assessment` | Compatibility re-exports |
| `asset_store` | `asset_store` | Asset resource implementation and executable verification/release check |
| `cli` | `commands.cli` | Compatibility re-exports |
| `design` | `planning.design` | Compatibility re-exports |
| `design_catalog` | `planning.design_catalog` | Compatibility re-exports |
| `diagnostics` | `utils.diagnostics` | Compatibility re-exports |
| `equip_discovery` | `equip.equip_discovery` | Compatibility re-exports |
| `equip_plan` | `equip.equip_plan` | Compatibility re-exports |
| `equip_publication` | `equip.equip_publication` | Compatibility re-exports |
| `equip_reverse` | `equip.equip_reverse` | Compatibility re-exports |
| `init_plan` | `initialization.init_plan` | Compatibility re-exports |
| `init_publication` | `initialization.init_publication` | Compatibility re-exports |
| `inspection` | `lifecycle.inspection` | Compatibility re-exports |
| `maintenance` | `lifecycle.maintenance` | Compatibility re-exports |
| `options` | `commands.options` | Compatibility re-exports |
| `registry` | `commands.registry` | Compatibility re-exports |
| `scaffold_files` | `initialization.scaffold_files` | Compatibility re-exports |
| `scope` | `utils.scope` | Compatibility re-exports |
| `serialization` | `utils.serialization` | Compatibility re-exports |
| `setup_transaction` | `lifecycle.setup_transaction` | Compatibility re-exports |
| `skill_artifacts` | `skills.skill_artifacts` | Compatibility re-exports |
| `skill_input` | `skills.skill_input` | Compatibility re-exports |
| `skill_policy` | `skills.skill_policy` | Compatibility re-exports |
| `skill_tickets` | `skills.skill_tickets` | Compatibility re-exports |
| `skill_tools` | `skills.skill_tools` | Compatibility re-exports; legacy `python -m` entry point |
| `skill_verify` | `skills.skill_verify` | Compatibility re-exports |
| `tool_prerequisites` | `skills.tool_prerequisites` | Compatibility re-exports |

### Caller inventory and disposition

- Public Python imports documented in the member README include the five
  explicitly named compatibility modules (`cli`, `registry`, `options`,
  `diagnostics`, `serialization`) and the other relocated domain and skill
  helpers. `tests/test_cli.py::test_legacy_imports_and_independent_utilities`
  checks every shim's exported symbol identity in a fresh interpreter.
  The current policy example uses `ai_factory.skills.skill_policy.pinned_policy_steps`.
- The installed `factory` entry point resolves to `ai_factory.commands.cli:main`.
  `code-scout` remains a separate distribution and console command. The
  asset verifier remains `python -m ai_factory.asset_store` (including
  `--release-check`). `python -m ai_factory.skills.skill_tools` is the
  canonical helper invocation for README examples and subprocess tests.
- `tests/ai_factory/fixtures/baseline/replay.py` now generates invocations of
  `ai_factory.skills.skill_tools` for the Python runtime; the TypeScript
  reference branch retains its original entry point. The legacy
  `python -m ai_factory.skill_tools` entry point is exercised alongside the
  canonical one by the installed-wheel test in `tests/test_assets.py`,
  including invalid invocation and missing Scout diagnostics. The usage
  message deliberately retains the original module spelling to preserve
  observable stderr and the frozen replay captures.
- Runtime and ordinary test imports were already canonical after US-028
  through US-032. Patch targets are the actual consumer bindings:
  `ai_factory.planning.assessment.run_tool` in `tests/test_assessment.py`,
  `ai_factory.equip.equip_plan.verify_assets` in `tests/test_equip_plan.py`,
  and `ai_factory.lifecycle.setup_transaction._record` and
  `ai_factory.lifecycle.setup_transaction.os.link` in
  `tests/test_setup_transaction.py`. The `os.open` patch in the ticket
  export test targets the standard library. Environment and `sys.argv`
  patches are independent of Factory module paths.
- The packaged `assets/references/skill-helpers.md`, engineering skill
  bundles `bakeoff`, `prototype`, `factory-diagnose`, `factory-migration`,
  `factory-story`, `factory-tdd`, `factory-tickets` and `factory-verify`,
  and eight entries in `assets/skills/catalog.json` refer to the historical
  `packages/core/dist/skill-tools.js`. These are pinned source assets.
  The equip planner recognizes the historical resource reference; the
  README documents the Python helper equivalents. Retain the original
  assets, manifest and frozen JSON captures for independent qualification
  and provenance. Their legacy invocation text is part of the retained
  asset bytes and remains subject to the US-032 qualification hold.

No dependency, entry point, asset pin, archived input, or frozen capture
change is needed for this caller migration.

## US-034 consolidated compatibility exports

The 25 import-only root modules listed in the US-033 inventory now resolve
through `ai_factory.compat`. Its allowlist records each canonical owner and
original `__all__`. Legacy imports load the owning implementation on demand
and preserve exported object identity and the separate legacy namespace.
New code and patch targets continue to use canonical module paths. Importing
`ai_factory` installs the resolver without loading command or skill modules.

The remaining root Python files are `__init__.py`, `asset_store.py` and
`skill_tools.py`. The latter remains an executable entry shim for the
historical helper invocation documented in the member README and exercised
by the installed-wheel tests. The asset store still owns resource lookup and
verification, with relocation scheduled for US-035. Both helper module paths
retain the historical usage and missing-Scout diagnostics. No dependency
manifest, console entry point, pinned asset, or archived input was changed.


## US-035 packaged resource ownership

`ai_factory.resources.asset_store` owns verification and lookup of the
unchanged `ai_factory/assets/` data tree. The asset root is the installed
package directory, and manifest paths remain relative to it.
The documented `python -m ai_factory.asset_store` invocation, including
`--release-check`, continues through a root entry shim. New imports and
invocations use the resource package. Source and wheel tests exercise both
entry points from unrelated directories, including missing and modified
assets. The wheel inventory is verified against the pinned manifest.

## US-036 shared source and independent packaging (2026-12-23)

Factory now lives at `src/ai_factory`, and its manifest and lock live at
`packaging/factory`. `scripts/stage_factory.py` copies the package and
metadata to a fresh temporary project. `scripts/factory.sh` builds and
installs it with uv for test and CLI execution, and lints the authoritative
source and current tests. Scout's wheel selection remains `src/code_scout`.
The installed-wheel integration test builds both projects from clean source
copies, including both packages in the Scout build input, before verifying
independent and combined installations.

Root-invoked verification:

- `scripts/factory.sh test -q` passed 263 tests in 773.99 seconds.
  The shell emitted an EOF diagnostic during teardown because the build
  branch of the script was edited while pytest ran. The final script passed
  syntax checking and `scripts/factory.sh test -q -k independent_wheels_and_coexistence`
  completed cleanly (1 passed, 262 deselected in 73.29 seconds).
- `scripts/factory.sh lint` and `ruff check src/code_scout tests scripts`
  passed.
- `uv run --locked pytest` returned 1006 passed, 25 skipped and the same
  two pre-existing documentation failures recorded in US-025/027/028
  (43.13 seconds). Scout's source identity audit passed.
- `scripts/factory.sh build --out-dir "$wheelhouse"` built
  `ai_factory-0.1.0-py3-none-any.whl` in a fresh output directory.
  Both documented CLI help commands succeeded.

The Factory asset manifest and runtime lock, Scout manifest and lock,
and frozen research inputs retain their original contents.

## US-037 root tests and guides (2026-12-23)

Factory tests and fixtures now reside in `tests/ai_factory` and the guides
in `docs/ai_factory`. All 42 project files remaining in the former member
were accounted for and relocated (40 test and fixture files, two guides).
The retired directory contains only the ignored local virtual environment
and pytest and Ruff caches, preserved in place. Historical inventory paths
and frozen captures retain their original contents.

The root Scout pytest and Ruff configuration excludes Factory. The Factory
script uses its staged project configuration and limits conftest discovery
to the Factory test subtree. Its independent installed package supplies the
runtime dependencies. Scout's identity audit scopes tests and guides to
Scout-owned paths. CI runs both checks in independent jobs, retaining full
Git history for the Factory wheel coexistence comparison.

Final verification from the repository root:

| Command | Result |
| --- | --- |
| `scripts/factory.sh test -q` | 263 passed in 777.71 seconds, exit 0 |
| `scripts/factory.sh lint` | All checks passed |
| `uv run --locked pytest` | 1,006 passed, 25 skipped, two existing documentation failures in 44.86 seconds |
| `ruff check src/code_scout tests scripts` | All checks passed |
| `scripts/factory.sh run factory --help` | Exit 0 |
| `uv run --locked code-scout --help` | Exit 0 |
| `bash -n scripts/factory.sh` and `git diff --check` | Passed |

Scout collected 1,033 items. The two failures match the US-036 baseline:
`test_packaged_skills_route_search_and_evidence_workflows` (111 lines versus
110 allowed) and `test_evidence_doc_documents_prefixed_wrapper_skill_boundary`
(missing readiness evidence document). Factory wheel and coexistence tests
passed, including the pinned Scout wheel inventory and Factory asset pins.

## US-038 independent releases from the shared source tree (2026-12-23)

The coexistence gate reconstructs a fresh checkout from the current Git
tracked and non-ignored untracked files, excluding deleted files and local
environments. It asserts the former Factory member is absent. Factory is
staged using the reconstructed checkout's script and metadata. Both builds
use checked locks and offline wheel builds.

| Wheel (Python >=3.11) | Members | SHA-256 |
| --- | ---: | --- |
| `code_scout-0.1.0-py3-none-any.whl` | 118 | `4fe7baedd3b8eb57da2d3cfc1ed9f9f46c730d780d41369043d35a6fa38aa8ea` |
| `ai_factory-0.1.0-py3-none-any.whl` | 270 | `30e7b5b37f2dc437b48a3d6983052177398d0c9c7a1bdd5e803c4bebf00167a8` |

The exact payload checks include distribution metadata, every owned Python
module and the 226 Factory asset pins plus their manifest. Scout's wheel is
byte-identical to US-032. Factory's reduced member count reflects the removal
of 25 physical compatibility modules and the addition of the compatibility
and resources packages. Both entry points remain
`code-scout = code_scout.commands.cli:app` and
`factory = ai_factory.commands.cli:main`.

Three disposable CPython 3.12.13 environments passed dependency checks and
isolated import checks. Scout alone installed only Code Scout; its optional
tree-sitter extra was excluded. Factory alone installed AI Factory and
`jsonschema==4.26.0`, `attrs==26.1.0`,
`jsonschema-specifications==2025.9.1`, `referencing==0.37.0`,
`rpds-py==2026.9.1` and `typing-extensions==4.16.0`.
The shared environment contained exactly the union. Factory requires
`jsonschema>=4.23`; neither distribution requires the other. All 29 remaining
non-initializer Factory modules imported as the first Factory import in
separate isolated interpreters in both Factory-only and shared environments.

The installed Factory CLI completed setup planning, interruption after
publication, recovery and repeat with verified writes and an unchanged
checkout. Both helper invocation paths produced the historical empty-input
error. The Factory-only Scout prerequisite returned exit 2, and the shared
environment satisfied it. Native Scout verification matched across the
Scout-only and shared installations, including failed cross-repository gate,
successful retry, stale finish refusal, retained dirty bytes and session finish.

The US-032 qualification replay was repeated against the fresh standalone
Factory wheel with Node 24.17.0, using the retained Node runtime after checking
all 374 historical file pins. All 73 normalized observations and exit codes
matched the frozen Python capture. All 17 snapshot names matched; the
non-journal images matched after excluding only the two workspace-identity
bindings in design.json. The lifecycle comparator reproduced the historical
contract and write differences and PATH selection preserved the workspace.
The existing cutover and redistribution holds remain in effect. The archived
Scout checkout was clean at its pin, and the archived Factory inventory
reproduced 487 entries and fingerprint
`b05a38810cd242d89c7a59926f3fbc0726e2850fc431e7bb463a79812b340a5a`.

### Layout and test discovery

The root Scout suite checks the authoritative source directories and absence
of project files at the retired member path, the three allowed Factory root
modules, and AST imports between the runtime distributions. Factory tests are
now a Python package with relative test imports to avoid duplicate module
names during combined collection. The root README documents a temporary
combined development environment. The isolated Scout collection returned
1,036 node IDs, isolated Factory collection returned 263, and the combined
root collection returned 1,299. Comparing the complete node ID multisets
confirmed the independent collections are disjoint and every combined node
appears exactly once.

### Root quality checks

| Command | Result |
| --- | --- |
| `scripts/factory.sh test -q` | 261 passed, 2 failed in 780.04 s on the initial implementation |
| `scripts/factory.sh test -q -s -k independent_wheels_and_coexistence` | Passed in 165.64 s after correcting the installed recovery working directory |
| `scripts/factory.sh test -q -k baseline_preview_contract` | Passed in 18.13 s after correcting the function-local test import |
| `scripts/factory.sh lint` | All checks passed |
| `ruff check --config packaging/factory/pyproject.toml src/ai_factory tests/ai_factory` | All checks passed on final files |
| `ruff check src/code_scout tests scripts` | All checks passed |
| `uv run --locked pytest` | 1,009 passed, 25 skipped, 2 failed in 50.98 s on final Scout files |
| `bash -n scripts/factory.sh` and `git diff --check` | Passed |

All 263 Factory cases passed across the full run and the two corrective
reruns. The complete Factory suite was run once, with the two failures
corrected and independently rerun. Scout's two failures are the same
documentation checks recorded by US-032 and US-037 (the CLI skill's 110-line
limit and the absent readiness evidence document). All three new layout
guards passed. Neither runtime source tree nor either dependency lock changed
in this story.

