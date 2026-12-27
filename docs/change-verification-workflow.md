# Change-verification workflow

Code Scout can retain and verify a dirty, explicitly selected workspace without requiring a commit, an index, a scan, or a model. This is a local-cooperative workflow: it records exact bytes and detects drift relative to its receipts, but it is not a sandbox or a boundary against another same-user process.

The disposable fixture at [`tests/code_scout/fixtures/change-verification`](../tests/code_scout/fixtures/change-verification) demonstrates the complete P0 lifecycle. It has two editable repositories (`api`, `client`) and an immutable reference repository (`schemas`). It uses only `git`, `sh`, and `python3`; no network service, Code Scout graph index, extractor, or model configuration is involved.

## Run the disposable example

Run this from a checkout of Code Scout on macOS or Linux. `python3` and Git must be available on `PATH`; the fixture gates deliberately use no package manager. The runner rejects unsupported platforms before it starts a gate. Copying into a fresh temporary directory keeps all generated Git and receipt state disposable:

```sh
fixture=tests/code_scout/fixtures/change-verification
workspace=$(mktemp -d "${TMPDIR:-/tmp}/code-scout-verification.XXXXXX")
rmdir "$workspace"
sh "$fixture/bootstrap.sh" "$workspace"
uv run code-scout change session begin --workspace "$workspace" \
  --repo api=api --repo client=client --reference-repo schemas=schemas \
  --policy verification.toml --profile demo --format json
```

Save the returned `session_id` as `SESSION`. Bootstrap commits each fixture's starting contents once, then deliberately leaves dirty edits in both editable repositories and a dirty `api/src/legacy.txt`. Do not commit, stage, stash, or reset after `session begin`: every later comparison is a retained checkpoint, not a convenient Git boundary.

The frozen profile gives every selected file one owner. Repository files belong to their declared repository; `integration/check_contracts.py` is a workspace input and protected workspace input; the selected policy source is independently measured. `schemas` participates in the aggregate candidate and final cross-repository gate, but as a `reference` member it must remain at exactly its admitted contents. Do not edit it in this example.

Start task A and make the deliberately incomplete cross-repository change:

```sh
uv run code-scout change begin A --session "$SESSION" --workspace "$workspace" --format json
# Save the returned change_id as A.
rm "$workspace/api/src/legacy.txt"
printf 'api=1\ndirty-before-session=yes\ncontract=trial\n' > "$workspace/api/src/state.txt"
uv run code-scout change verify "$A" --workspace "$workspace" --format json
```

`api-check` and `client-check` pass, while `cross-repository-contract` fails: the client has not declared the contract and the API value is `trial`. The failed run is retained and can be inspected with `change evidence RUN_ID`; it is not discarded when the same active attempt is repaired.

Repair task A, rerun the whole frozen profile, and retain the successful run ID as `RUN_A`:

```sh
printf 'api=1\ndirty-before-session=yes\ncontract=ready\n' > "$workspace/api/src/state.txt"
printf 'client=1\ndirty-before-session=yes\ncontract=ready\n' > "$workspace/client/src/state.txt"
uv run code-scout change verify "$A" --workspace "$workspace" --format json
```

Before finishing, demonstrate candidate binding. Changing any selected content after `RUN_A` makes `change finish` reject that run; restore the exact candidate before finishing it:

```sh
printf 'api=1\ndirty-before-session=yes\ncontract=ready\nextra=unverified\n' > "$workspace/api/src/state.txt"
uv run code-scout change finish "$A" --run "$RUN_A" --workspace "$workspace"
# Rejected: the live candidate no longer matches RUN_A.
printf 'api=1\ndirty-before-session=yes\ncontract=ready\n' > "$workspace/api/src/state.txt"
uv run code-scout change finish "$A" --run "$RUN_A" --workspace "$workspace" --format json
```

`legacy.txt` is absent live, but the task-window comparison still retains its before bytes and source digest. Use `change show "$A" --format json` to inspect that deletion; a current Git diff cannot recover the original dirty baseline if it was never committed.

Task B intentionally overlaps A's API file and also edits the client. Its baseline is the actual cumulative workspace after A, not an inferred ownership boundary:

```sh
uv run code-scout change begin B --session "$SESSION" --workspace "$workspace" --format json
# Save the returned change_id as B.
printf 'api=1\ndirty-before-session=yes\ncontract=ready\nfeature=b\n' > "$workspace/api/src/state.txt"
printf 'client=1\ndirty-before-session=yes\ncontract=ready\nfeature=b\n' > "$workspace/client/src/state.txt"
uv run code-scout change verify "$B" --workspace "$workspace" --format json
# Save the successful run_id as RUN_B, then:
uv run code-scout change finish "$B" --run "$RUN_B" --workspace "$workspace" --format json
uv run code-scout change show "$A" --workspace "$workspace" --format json
```

The final `show` keeps A's completion receipt historical but reports current applicability as `different`, because B changed the aggregate contents. It does not reopen A, transfer ownership, or make B's task window include all earlier dirty work. A retry of `change finish "$A"` returns the historical receipt with that applicability; an initial finish with later edits is rejected as shown above.

With no active attempt, the final gate run is session-scoped and again executes all three declared gates against all three members. Old task passes cannot be combined to substitute for it:

```sh
uv run code-scout change session verify "$SESSION" --workspace "$workspace" --format json
# Save the returned run_id as FINAL_RUN.
uv run code-scout change session finish "$SESSION" --run "$FINAL_RUN" --workspace "$workspace" --format json
```

The final integration gate checks the API, client, and unchanged schema bytes. Session finish writes a historical receipt only when `FINAL_RUN` is verified, fresh for the session lifecycle, and still matches the locked live candidate. It never commits, restores checkpoints, changes a Ralph task queue, or marks a story complete. The finished session rejects attempts and further runs; start a new session for later dirty work.

## Reusing profile evidence for story commands

The fixture's shared story-command map in
[`tests/code_scout/fixtures/change-verification/README.md`](../tests/code_scout/fixtures/change-verification/README.md)
aligns `api-check`, `client-check`, and `cross-repository-contract` with their
exact profile commands. The repaired `RUN_A` path above is one execution path:
it supplies command evidence for a criterion that names the same gate and
candidate, without running those commands twice. It does not prove unrelated
story requirements. For example, “the API task included a user-visible release
note” remains unmet/unobserved despite a green `demo` profile because neither a
gate nor a retained inspection observes it.

## What the comparisons mean

| View | Baseline and candidate | What it cannot establish |
| --- | --- | --- |
| Task window | Attempt `before` checkpoint → its run candidate | Exclusive ownership; manual/intervening edits are observed, not attributed. |
| Cumulative session | Session initial checkpoint → run candidate | A Git history or a clean tree. |
| Recorded Git diff | Recorded `HEAD` → current content per repository | Dirty pre-session baseline bytes or aggregate workspace input bytes. |
| Historical receipt | Frozen policy + retained candidate at the time of a run | That later live contents remain verified. |

`VERIFIED` means only that required gates from one frozen profile passed for one retained aggregate candidate with required evidence. It does not imply complete test coverage, every test's execution, requirement completion, release safety, or a graph-backed impact conclusion. Missing graph evidence is advisory and does not prevent this deterministic no-index/no-model path.

## Single-repository variant

The same session, checkpoint, attempt, run, and receipt contracts apply with one editable member. Use the fixture's `single-repo.toml`; it has the same frozen profile shape and one repository gate:

```sh
single=$(mktemp -d "${TMPDIR:-/tmp}/code-scout-verification-single.XXXXXX")
rmdir "$single"
sh "$fixture/bootstrap.sh" "$single"
uv run code-scout change session begin --workspace "$single" \
  --repo api=api --policy single-repo.toml --profile demo --format json
# Save SESSION_ONE; then begin, edit, verify, finish, and session-verify as above.
```

The copied `client` and `schemas` directories are outside this session's declared scope. They are not silently included just because they share a parent.

## Shared-directory limits

Admission and lifecycle operations lock declared Git worktree identities in a canonical order and capture repeatedly to reject unstable reads. This coordinates Code Scout sessions using the same worktree; it does not serialize arbitrary editors, Git commands, or other tools. A concurrent edit can produce an unstable-capture error or `current_applicability=unknown`; rerun only after the workspace is stable. Locks do not provide cross-user or hostile-process protection.

The fixture and this guide are original Code Scout documentation and fixture code. They adapt no ESF source. The implementation ports concepts from ESF under the project’s documented provenance boundary; any future copied ESF code or substantial tests must preserve its MIT and Machinist attribution notices.

## Reviewed behavioral scenario definitions (version 1)

The separate workspace-root [behavior.toml example](../tests/code_scout/fixtures/behavior/behavior.toml)
defines one profile and a nonempty collection of file-JSON scenarios.
Load it with `code_scout.verification.behavior.load_behavior(workspace, profile="demo")`.
The parser requires explicit positive limits for JSON input bytes and reported
differences, stable unique scenario and assertion IDs, and the `exact-json`
comparison rule for complete documents. Paths are literal workspace-relative
paths. Unknown fields, unsupported versions and rules, duplicate identifiers,
empty assertion lists, parent traversal and symlink escapes are invalid.

The pure `code_scout.verification.behavior.comparison.compare_json` function
accepts expected and actual UTF-8 JSON bytes and the profile's
`max_json_bytes` and `max_differences` limits. Its result has a `passed`
property, a tuple of differences and a `truncated` flag. Each difference
contains a JSON Pointer (the empty string identifies the root) and expected
and actual typed values. Missing members have kind `missing`, distinct from
`null`. Object keys are visited in sorted order and arrays in index order.
Numbers compare by exact numeric value using integers and decimal values;
booleans are a separate type. Duplicate keys, nonfinite numbers (including
decimal literals that overflow finite floating-point range), malformed JSON
and over-limit input raise `InvalidObservation` with the affected side.
Both documents are validated before comparison; limiting the reported
differences cannot turn a mismatch into a pass.

Optional exception tables belong to the owning assertion in the protected
scenario definition. For example, append these to an existing assertion:

```toml
[[scenarios.assertions.exceptions]]
path = "/timestamp"
kind = "volatile"
reason = "Generated by the response clock"

[[scenarios.assertions.exceptions]]
path = "/version"
kind = "delta"
reason = "Approved response version upgrade"
before = "1"
after = "2"
```

Pass the loaded assertion's immutable `exceptions` tuple as the
`rules` argument to `compare_json`. Paths use exact JSON Pointers with
RFC 6901 escaping. Volatile exceptions require a changed, present scalar of
the same string, number or boolean type on both sides. Delta values are
JSON literals encoded as TOML strings and must match the exact typed before
and after scalar values. Reasons are mandatory. Root paths, wildcard syntax,
container exclusions, overlapping paths, unused or inapplicable exceptions
and comparisons with all coverage exempted raise `InvalidRule` (invalid
definitions raise `ConfigError` on load). The remaining fields, including
structural comparisons, must still match. An unchanged field with an
exception is unused. All exceptions are checked even if the mismatch report
reaches its limit.

The comparison result includes `rule_digest`, a SHA-256 of the path-sorted
JSON array of rule fields (path, kind, reason, before, after), and
`applied_paths` in comparison order. Original `expected_bytes` and
`actual_bytes` remain available for inspection without normalization or
modification. The reviewed TOML source and definition digests also bind
the exception declarations.

Each scenario declares a reviewed fixture and a candidate output path. The
observer path identifies the reviewed observation implementation. The optional
`[baseline]` table selects a reviewed bundle by path and lowercase SHA-256;
omit it while preparing the initial baseline. The example uses a synthetic
digest placeholder. Select an actual reviewed bundle before comparison.
The definition digest hashes canonical JSON of the parsed TOML excluding the
baseline table, allowing a bundle to bind its definition before promotion.
The source digest hashes the original TOML bytes, including the baseline
selection and comments.

Declare the reviewed files in the native policy before session admission.
For the example, these are the workspace-owned paths; repository-owned
fixtures and outputs belong in their owning repository policy instead.

```toml
schema_version = 1

[profiles.demo]
workspace_input_paths = ["outputs/price.json"]
workspace_protected_paths = [
    "behavior.toml",
    "reviewed/request.json",
    "reviewed/observer.py",
    "reviewed/baseline.json",
]

[profiles.demo.repositories.api]

[[profiles.demo.steps]]
id = "behavior-compare"
behavior_report = true
scope = "workspace"
repositories = ["api"]
argv = ["code-scout", "behavior", "compare", "--profile", "demo", "--workspace", ".", "--format", "json"]
```

The example step uses the existing native executable gate contract. The native session
checkpoint protects the original scenario bytes, baseline selection, fixture,
reference and observer. Candidate outputs are editable verification inputs
and participate in the candidate digest. Generate them before verification,
since changing a selected input during a gate invalidates the run.


### Preparing an immutable JSON reference

The library operation `code_scout.verification.behavior.baseline.capture_baseline`
accepts local, synthetic observations from a controlled known-good source.
Its `Capture` record requires the full source revision and SHA-256 content
identity supplied by the caller, the observer file SHA-256, the scenario
definition digest and one `Observation` per declared scenario. Each observation
contains the original UTF-8 JSON bytes, the reviewed fixture SHA-256 and one
successful boolean health check per declared assertion ID. The capture caller
is responsible for obtaining these results from the reviewed observer on the
known-good source. Capture validates actual fixture and observer file identities,
complete scenario and assertion coverage, and bounded valid JSON.

The output directory must be outside the workspace. A version 1 JSON bundle
preserves the original document bytes as UTF-8 strings, with provenance and
health results. The complete serialized bundle is limited to 16 MiB, and each
document also respects the profile's JSON limit. Capture stages a digest-named
file by flushing a private temporary file and exclusively linking it under its
final name. An identical existing file is reusable after byte readback; a
different file at the same name is rejected. An interruption before publication
leaves no final reference.

Review the staged bundle and explicitly copy its bytes to the protected
reference path. Set the reviewed SHA-256 in `behavior.toml` before admitting
the native session. The read-only `read_reviewed_baseline` operation requires
that selection and verifies its digest. Recapture only prepares another proposal
and never updates the selection or the protected reference. Use synthetic,
secret-free fixtures, observation documents and source identities.

Use the installed CLI to stage a proposal from a controlled observer's manifest:

```sh
code-scout behavior capture --profile demo --workspace "/tmp/known good" \
  --manifest "/tmp/observations.json" --output "/tmp/baseline proposals" --format json
```

Profile lookup reads the single `behavior.toml` at the selected workspace root
and requires its profile name to match `--profile` exactly. The manifest and
proposal directory are paths relative to the invocation directory or absolute
paths. The workspace defaults to `CODE_SCOUT_WORKSPACE` or the current directory.

The manifest is a UTF-8 JSON object with the following fields (replace example
digests with actual SHA-256 values and supply the full source revision):

```json
{
  "source_revision": "<full source revision>",
  "source_content_sha256": "<source content SHA-256>",
  "observer_sha256": "<observer file SHA-256>",
  "scenario_digest": "<profile definition digest>",
  "observations": [
    {
      "scenario_id": "price",
      "fixture_sha256": "<fixture file SHA-256>",
      "document": "{\"price\":100}",
      "health": {"price-document": true}
    }
  ]
}
```

Obtain the manifest from the controlled known-good observer run. The profile's
`definition_digest` is available via `load_behavior`; the caller supplies the
source identities and actual health checks. Capture validates the manifest and
stages only complete, healthy observations. JSON output contains `bundle_id`
(the content digest), `sha256`, sorted scenario IDs in `coverage`, and the
absolute proposal `path`. Invalid input exits nonzero. Recapture leaves the
selected baseline file and policy bytes untouched.

### Comparing candidate observations

Invoke the reviewed gate directly with:

```sh
code-scout behavior compare --profile demo --workspace . --format json
```

The reviewed Python observer runs from the workspace root with the installed
Scout interpreter. It must exit zero and emit one JSON object on stdout with
exactly an `observations` array. Each entry has the same four fields as the
capture manifest observation above. All declared scenario and assertion IDs
must appear exactly once, with every health value literally true. The document
string must contain the exact UTF-8 bytes at the declared candidate path.
The gate independently verifies the selected bundle digest, profile, scenario
definition, observer bytes, fixture bytes and complete coverage before applying
the reviewed assertions. Observer failure, contradictory output, missing
evidence and malformed inputs exit 2. A measured unapproved difference exits 1.
Complete passing observations exit 0. Reports contain deterministic assertion
results, typed differences (decimal values are rendered as exact strings),
exception digests and applied paths. The observer has a 30-second execution
timeout and a 16 MiB result limit.

The disposable change-verification fixture includes a separate
`behavior-verification.toml` policy with the three original gates and a required
protected behavior step. Use that policy with `change session begin` and profile
`demo`. Its candidate file is `outputs/price.json`; changing the price from
100 to 125 makes the behavior step fail. The original demonstration policy
remains available for native process-gate examples.


### Native comparison evidence

Set `behavior_report = true` on a required workspace-root behavior comparison
step. Scout expects the complete canonical JSON stdout stream from the comparison
command and validates it against the captured candidate files, reviewed baseline
and protected observer and scenario identities. The exit code must agree with
the comparison. Missing, invalid or truncated streams and failed artifact writes
prevent verification. Ordinary steps retain their process-exit semantics.

The native run lists a `gates/<gate-id>.behavior.json` artifact alongside the
stdout and stderr logs. It binds the run, gate, candidate, policy, scenario,
observer and baseline digests, individual checks and scenario verdicts. The
original candidate and baseline observations are referenced by their checkpoint
blob hashes; the expected document hash identifies the embedded baseline
observation. Use `code-scout change evidence RUN --format json` to inspect
the run and verify the referenced artifact and checkpoint hashes.

Only explicitly allowlisted nonstandard environment values are treated as
secret values for behavior gates. Matching output is redacted in logs and
rejected in mandatory reports. Keep secrets out of declared observation and
checkpoint files, which retain original bytes. All evidence is subject to the
frozen output and total run payload limits.

Local SHA-256 integrity detects missing or altered bytes relative to the retained
manifest. A party able to replace the entire local receipt and its hashes can
forge that record. External signed receipts require independent signer identity,
trusted public keys, signature verification and binding to the same candidate
and policy.

### Historical behavior diff

```sh
code-scout behavior diff --run RUN_ID --workspace . --format json
code-scout behavior diff --run RUN_ID --workspace .
```

The command reads validated native run evidence and displays retained scenario
and assertion outcomes, JSON Pointer differences with typed expected and actual
values, and current workspace applicability. JSON includes observation references
and truncation flags. It uses the native applicability check against the
retained candidate and never executes the observer or verification gates.
Exit 0 indicates readable behavioral evidence, including failed historical runs.
Exit 1 indicates unavailable evidence (including legacy runs without a behavior
report, missing runs and corrupt artifacts). Current applicability describes
candidate identity. Acceptance requires the native verification and finish
workflow.

### First independently usable milestone (US-010)

The reviewed file-JSON comparison, required native gate, retained evidence and
candidate-bound finish form a complete offline workflow. From the project root,
with the installed `code-scout` on PATH, run the disposable demonstration:

```sh
scratch=$(mktemp -d)
workspace="$scratch/workspace"
sh tests/code_scout/fixtures/change-verification/bootstrap.sh "$workspace"
cd "$workspace"
scout_json() { code-scout "$@" --workspace "$workspace" --format json; }
scout_json change session begin --repo api=api --repo client=client \
  --reference-repo schemas=schemas --policy behavior-verification.toml --profile demo
# Set SESSION to the returned session_id.
scout_json change begin US-010 --session "$SESSION"
# Set CHANGE to the returned change_id.
printf 'contract=ready\n' >> api/src/state.txt
printf 'contract=ready\n' >> client/src/state.txt
printf '{"price":125}' > outputs/price.json
scout_json change verify "$CHANGE"                          # exit 1
# Set FAILED_RUN to the returned run_id.
scout_json change evidence "$FAILED_RUN"                      # exit 0
scout_json behavior diff --run "$FAILED_RUN"                  # exit 0
scout_json change finish "$CHANGE" --run "$FAILED_RUN"         # exit 1
printf '{"price":100}\n' > outputs/price.json
scout_json change verify "$CHANGE"                          # exit 0
# Set RUN to the new run_id.
printf '{"price":150}' > outputs/price.json
scout_json change finish "$CHANGE" --run "$RUN"                # exit 1
scout_json change evidence "$RUN"                             # exit 0, different
printf '{"price":100}\n' > outputs/price.json
scout_json change finish "$CHANGE" --run "$RUN"                # exit 0, matches
printf '{"price":175}' > outputs/price.json
scout_json change finish "$CHANGE" --run "$RUN"                # exit 0, different
scout_json behavior diff --run "$RUN"                          # exit 0, different
```

The first run exposes a required failed behavior gate with `/price` expected
100 and actual 125, while the three original gates pass. Repair yields a new
verified run. A subsequent edit prevents initial finish until the verified
candidate is restored byte for byte. After completion the same receipt remains
historical and applicability reflects later drift. Review the reference files,
pre-existing dirty state and receipt identities in the automated qualification.

Run the qualification from the project root:

```sh
UV_OFFLINE=1 uv run --locked pytest -s tests/code_scout/behavior/test_behavior_milestone.py
```

It exercises the same public JSON command sequence in a shell and
through a simulated agent's subprocess argv, with independent disposable
sessions, attempts, runs and receipts. Both callers use the installed CLI and
require identical measured comparison results without a model. Human review
remains required for requirements outside the measured scenario and assertions,
including whether the reviewed reference and coverage meet the task's intent.

### Opt-in local HTTP observations

A reviewed Python observer can call
`code_scout.verification.behavior.http.observe_http` to collect a real JSON
response from a fixed loopback IP and port. Keep the approved origin, expected
status, response field allowlist, timeout and byte limit in the protected
observer. The protected request fixture is JSON, for example
`{"method":"GET","route":"/items"}`. Routes must be origin-relative, and the
observer uses direct HTTP with no proxy, redirects or retries. POST requires a
JSON body and a reset callback for a caller-owned disposable server fixture.
The callback must restore an isolated, quiescent fixture before and after each
request, including after collection failure.

```python
from pathlib import Path
from code_scout.verification.behavior.http import observe_http

fixture = Path("reviewed/request.json").read_bytes()
result = observe_http(
    origin="http://127.0.0.1:8080",
    fixture=fixture,
    expected_status=200,
    response_fields=("items",),
    timeout=3,
    max_response_bytes=65536,
)
```

The returned `document` contains the method, SHA-256 of the protected request
fixture, actual status and complete values of the selected response fields.
Select only fields and nested values safe for retained evidence. Authorization,
if required, is supplied separately at runtime and must never be embedded in
the fixture, observer source, URL or capture manifest. The helper also rejects
projected responses containing the supplied authorization value or token.

For capture, require `result.status_matches` in the manifest health checks and
explicitly review the proposed bundle. For comparison, a usable JSON observation
with an unexpected status still supplies its actual status for exact comparison
against the reviewed baseline. The observer health checks indicate whether
collection succeeded. Changed error responses and array contents are compared
by the existing exact JSON rule. Malformed JSON, missing required fields,
redirects, timeout and oversized responses raise `HTTPUnavailable`; the
comparison exits 2. A valid difference exits 1. A matching observation exits 0.

Collect the candidate document before the native checkpoint and write it into
the existing declared candidate input path. During verification the protected
observer collects again and emits the same observation envelope used by the
file-JSON gate. The native gate checks the observed bytes against that checkpoint
candidate and retains its comparison report. Follow the existing capture and
manual promotion steps above. The default sample policy requires no HTTP server.

Offline synthetic server controls (including the installed Scout CLI):

```sh
UV_OFFLINE=1 uv run pytest tests/code_scout/behavior/test_behavior_http.py -q -s
```

### Opt-in disposable SQLite observations

Use `code_scout.verification.behavior.sqlite.observe_sqlite` from a protected
Python observer with a reviewed synthetic JSON fixture. The supported schema
is `items(id INTEGER PRIMARY KEY, value TEXT NOT NULL)`. For example:

```json
{"seed":[{"id":1,"value":"old"}],"action":{"operation":"update","id":1,"value":"new"}}
```

The fixture supports `insert` and `update` with `id` and `value`, and `delete`
with `id` alone. Both sides start from the same seed in independent private
in-memory SQLite databases. The helper takes fixture bytes and a fixed target
mode (`commit`, `skip`, or `rollback` for synthetic fault controls). It accepts
no SQL, filesystem database paths, or connection URIs. Each side collects
one complete ordered snapshot before the action and one after its transaction
ends. All connections close on completion or interruption.

```python
from pathlib import Path
from code_scout.verification.behavior.sqlite import observe_sqlite

fixture = Path("reviewed/request.json").read_bytes()
result = observe_sqlite(fixture=fixture)
```

The result includes the pure keyed mutation comparison verdict and a bounded
JSON document containing four snapshots with their SHA-256 digests, the
schema SQL digest, canonical seed and action digests, and the original fixture
byte digest. A required mutation without an effect fails even when both sides
have identical snapshots. Invalid fixture parameters, ambiguous keys, SQLite
errors, and incomplete or oversized observations make collection unavailable.

For baseline capture, require `result.passed` as the manifest health result.
Review and promote the resulting bundle using the existing procedure. During
comparison, emit the complete `result.document` in the file-JSON observation
envelope with healthy collection when all four snapshots are available. The
protected observer recomputes the document during verification and the native
behavior gate compares it against the checkpoint candidate and approved
baseline. A complete missing effect or rollback differs from the passing
baseline and exits 1. Collection failure exits 2 and leaves no complete behavior
report. The existing native artifact and checkpoint blob retention bind the
report, fixture and complete observations to the run. The ordinary gates and
default installation need no database service.

Run the offline synthetic mutation and installed CLI controls with:

```sh
UV_OFFLINE=1 uv run pytest tests/code_scout/behavior/test_behavior_sqlite.py -q -s
```

### Opt-in browser workflow checkpoints

Provision a separate environment from the project directory. The base install
continues to provide both `code-scout` and `factory`.

```sh
uv venv /tmp/scout-browser
uv pip install --python /tmp/scout-browser/bin/python . 'playwright==1.57.0'
PLAYWRIGHT_BROWSERS_PATH=0 /tmp/scout-browser/bin/playwright install --only-shell chromium
```

Use `code_scout.verification.behavior.browser.observe_browser` in a worker
launched by the protected observer with that environment's absolute Python
path, `PLAYWRIGHT_BROWSERS_PATH=0`, and a deadline shorter than the observer's
30-second deadline. Provisioning can download dependencies. Collection uses
Chromium Headless Shell 143.0.7499.4 and serves the supplied UTF-8 HTML bytes
inside Chromium at `http://scout.invalid/` through request interception. Each
run uses a fresh 1280 × 800 context, with US English and UTC. Keep fixture
scripts and styles inline and use synthetic state initialized by the HTML.

The protected workflow JSON is a nonempty ordered array. Every checkpoint
has a unique `id`, a CSS `click` selector or `null`, a bounded `wait_ms`, and
one or more CSS `selectors` to inspect after the action and wait.

```json
[
  {"id":"initial","click":null,"wait_ms":0,"selectors":["#total","#confirm"]},
  {"id":"confirmed","click":"#confirm","wait_ms":0,"selectors":["#total","#confirm"]}
]
```

Pass this file as `workflow` and the local HTML bytes as `html`. Use the
scenario's `max_json_bytes` for the worker's byte limit. The resulting JSON
records the observer environment, workflow digest, and ordered checkpoint
observations. It includes action outcomes, selector match counts through the
length of each node array, visibility, visible text and control values, plus
tag, role, disabled and checked state. A missing match is an empty array.
Browser launch, version, timeout, transport and evidence limit errors make
collection unavailable.

Protect the baseline HTML, workflow, observer and worker in the native policy.
Capture and review the baseline from the approved fixture. Declare the target
HTML and precollected JSON as workspace inputs. During comparison the protected
observer reruns the worker against the target HTML and emits the same file-JSON
envelope as other required behavior scenarios. Set assertion health to true
for complete collection, even when observed values differ. The exact JSON
assertion checks every checkpoint and returns exit 1 for a difference. Missing
Playwright, Chromium or complete collection returns exit 2. Native verification
retains the behavior report and the original checkpoint document by digest.

Run the real Chromium controls after provisioning with
`UV_OFFLINE=1 SCOUT_BROWSER_PYTHON=/tmp/scout-browser/bin/python uv run pytest tests/code_scout/behavior/test_behavior_browser.py -q -s`.

### Optional screenshot and layout evidence

Use the same pinned, separately provisioned Playwright interpreter as the DOM
observer. The visual worker captures viewport PNGs at the reviewed workflow
checkpoints. It disables CSS animations and transitions, hides the caret,
and uses a consistent monospace family. Capture and compare on the same host
image with the same installed fonts. The report binds the browser versions,
platform, viewport and workflow digest.

Run the worker with a fresh output directory to propose a baseline.

```sh
PLAYWRIGHT_BROWSERS_PATH=0 /absolute/browser-env/bin/python \
  -m code_scout.verification.behavior.visual \
  --workflow reviewed/workflow.json --html reviewed/fixture.html \
  --output /absolute/review/baseline
```

Review the proposal's PNGs and create a reviewed JSON file alongside them.
Set `baseline` to the complete proposal `report.json` object, `metric` to
`"changed-pixel-ppm"`, and set the integer limits `max_changed_ppm` and
`max_layout_px`. Set `masks` to a map from every checkpoint ID to a list of
`[x, y, width, height]` rectangles in viewport pixels. Use an empty list for
each checkpoint with no approved masks. Masks exclude pixels from the image
score. The layout check still measures every reviewed selector.

Configure a required workspace process gate to invoke the worker with
`--reviewed` and `--reviewed-sha256` set to the reviewed JSON path and its
SHA-256. Protect the wrapper, reviewed workflow, JSON and baseline PNGs in
the native policy before admission. Declare the candidate HTML as a workspace
input. Use a fresh, retained output directory outside the candidate inputs
on each run. The gate's retained stdout gives the path to the comparison
report. Keep that directory with the gate evidence. Use the existing process
gate configuration for this worker.

Every checkpoint must pass both limits. Layout uses the largest absolute
change in x, y, width or height across matched boxes. The image check uses the
exact ratio of changed RGBA pixels to unmasked pixels. Equality at either
limit passes. The report records the effective limits, masks, image counts,
layout deltas and digest-bearing relative links for baseline, observed and
diff PNGs. Red pixels in the diff indicate changes. The worker exits 0 for
a passing comparison, 1 for a complete mismatch and 2 for invalid or missing
evidence. Only a completed comparison publishes a verdict report.

## Qualifying the optional workflow

Run these commands from `implementation/evidence-scout` after populating the
local uv cache and setting up the separate browser environment as above. The
locked base installation provides both commands. The tests create and populate
their own temporary multi-repository centers.

```sh
export UV_OFFLINE=1
uv sync --locked
uv run --locked code-scout --help
uv run --locked factory --help
uv run --locked pytest tests/ai_factory/packaging/test_coexistence.py
uv run pytest tests/code_scout/behavior/test_optional_workflow.py::test_base_only -qs

export SCOUT_BROWSER_PYTHON=/tmp/scout-browser/bin/python
uv run pytest tests/code_scout/behavior/test_optional_workflow.py::test_optional_center \
  tests/code_scout/behavior/test_behavior_visual.py -qs
uv run pytest
uv run ruff check src tests
```

The base test runs the API, client, and cross-repository contract gates in a
center without starting a browser, HTTP listener, or database service. It
asserts that Playwright is absent and shadows the `factory` executable with
a sentinel. The optional center uses the same three ordinary gates with one
required behavior gate covering three observations in a single report. HTTP
binds an ephemeral loopback port, SQLite uses private in-memory databases,
and Chromium renders the local fixture through its separate interpreter.
The visual control separately qualifies the screenshot and layout gate. The
installed-wheel coexistence test separately exercises Factory's reviewed
publication of the behavior sample and runs its native gate from the wheel.

### Capture and approve

Prepare the reviewed observer, fixture, and scenario definitions. Collect
known-good observations, including each scenario's health results, and
prepare the manifest described above. Use a disposable workspace and stage
the proposal outside it.

```sh
code-scout behavior capture --profile demo --workspace "$CENTER" \
  --manifest "$MANIFEST" --output "$PROPOSALS" --format json
```

Review the returned proposal's provenance, coverage, documents and health
checks. Verify the SHA-256 of the proposal bytes against the command output.
Explicitly copy the reviewed bytes into `reviewed/baseline.json` and set
`[baseline].sha256` in `behavior.toml` to that digest. Review these edits
together with the native policy that protects them. In the automated control,
the test plays the reviewer and copies the proposal only after asserting
coverage and the digest.

### Verify, review and repair

Admit a session with the reviewed policy and begin the change before editing.
Collect current candidate documents into the declared inputs before each
verification. Use the IDs from the JSON responses in the following commands.

```sh
code-scout change session begin --repo api=api --repo client=client \
  --reference-repo schemas=schemas --policy behavior-verification.toml \
  --profile demo --workspace "$CENTER" --format json
code-scout change begin US-018 --session "$SESSION" --workspace "$CENTER" --format json
code-scout change verify "$CHANGE" --workspace "$CENTER" --format json
code-scout behavior diff --run "$RUN" --workspace "$CENTER" --format json
code-scout change finish "$CHANGE" --run "$RUN" --workspace "$CENTER" --format json
```

| Control | Observed exit and evidence |
| --- | --- |
| Ordinary checks and completion | Verify 0, finish 0. Three ordinary gates passed. |
| Baseline proposal | Capture 0. Coverage included HTTP, SQLite, and browser. The selected file stayed unchanged until approval. |
| Malformed local HTTP response | Verify 2, finish 1. The behavior gate retained its run record without a complete behavior report. |
| Rolled-back SQLite mutation | Verify 1, finish 1. The behavior report contained all three observations and matched the retained artifact digest. |
| Repaired HTTP and SQLite results | Verify 0. |
| Reference repository byte drift after verification | Finish 1. |
| Declared candidate mode drift after verification | Finish 1. |
| Restore verified inputs | Finish 0. |
| Roll back to reviewed ordinary policy in a fresh session | Verify 0, finish 0, historical behavior diff 0 after optional profile removal. |

For a collection failure, inspect the failed gate and restore the collector
or fixture. For a structured difference, use the historical diff to identify
the mismatch, repair the candidate, precollect again and verify a fresh run.
For drift, restore the reviewed reference or review and admit an updated
configuration. Finish only from a passing run whose checkpoint still applies.

To remove the optional workflow, select the reviewed ordinary configuration
(`verification.toml` in the fixture) in a fresh session and remove the
optional profile from the active configuration. Keep the verification store
for historical reads. The rollback control removes the behavior definition,
optional policy and observer, then verifies that the ordinary policy makes
zero additional requests to the fixture and the previous run's diff still opens.

These controls cover synthetic local data, the pinned Chromium Headless Shell,
and the tested macOS ARM64 host. On that host the base control took 4.52 s,
and the optional center plus visual controls took 40.22 s. Browser collection
requires cached browser assets and
the host's loopback and browser process permissions. The visual test exercises
exact match, inclusive tolerance, layout shift, missing image and changed
reviewed thresholds. Integrated TransForge runtime qualification is outside
this scope.
