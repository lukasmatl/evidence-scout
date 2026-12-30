# Review Scout agent walkthrough

Run from the repository root with the wheel installed. Substitute BUNDLE from
the first plan's bundles[].id and RUN from an existing verification receipt.
Each operation takes exactly one selector. Use --workspace PATH to override
the current directory. Text is default. JSON emits one object per invocation.

~~~sh
review-scout plan --staged --rules rules.json --format json
review-scout context --staged --rules rules.json --bundle BUNDLE --max-characters 8000 --format json
review-scout review --base main --format json
review-scout review --run-id RUN --format json
review-scout review --run-id RUN --claims leads.json --format json
~~~

Staged compares HEAD with the index. Base compares committed HEAD with the
local merge base. Neither includes dirty overlays. Try main before creating
that branch to see an incomplete review with unknown coverage and empty evidence.
Git covers one repository's tracked .ts, .tsx, .mts and .cts files. Inspect
excluded paths and limitations for binaries, unsupported files and missing
relationships. An absent graph leaves dependencies unknown. Runs may span
repositories and use retained evidence only. Historical inputs require fresh verification.

Use the same optional workspace file rules.json throughout a comparison.
Globs match both rename sides, with * confined to one component. Skill names
are inert guidance. The host chooses approved installed skills.

~~~json
{"schema":"review-rules/1","rules":[{"id":"billing","revision":"1","axis":"spec","globs":["*.ts"],"language":"typescript","criteria":["minimum"],"skills":["factory-review"]}]}
~~~

Replan when selector identities, member digests, graph revision, algorithm
or rules change. Bundle IDs also bind changes and evidence. Presentation
limits leave identity stable. Context defaults to 16000 characters, 3000 per
file and ten units. Check omissions for whole ranges that did not fit.

For leads.json replace SCOPE with scope.id and REF with the failed observation's
ref from the first retained review. Keep this file outside tracked inputs.

~~~json
{"schema":"review-claims/1","scope":"SCOPE","claims":[{"id":"minimum","behavior":"charge below minimum","trigger":"45 minutes","consequence":"underbilling","next":"compare baseline invoice","refs":[{"id":"REF"}]}]}
~~~

For source refs supply the evidence id, repo, side (old or new), relative path,
inclusive one-based start and end and exact quote including line endings.
Unchanged consumers need a cited path or bound check. Inspect rejected entries.
Exit 0 includes empty comparisons and complete inspections of failed gates.
Exit 1 indicates incomplete coverage or rejected leads. Exit 2 indicates invalid input.

In factory-review, first compare the cited calculation with the minimum
criterion. Then run a standards pass under the caller's standards rules
(axis standards), checking whether tests cover boundary values. If the
baseline also fails, record the dispute with finding ID, candidate, author
and both observations in the host log. One agent can repeat both passes.
Replay supplies no independent certification. A citation establishes location.
Use Code Scout session verification under its frozen policy for a new check.
Review runs no gates, models or scans and grants no merge approval.

From the package root run `.venv/bin/python -m pytest -q tests/review_scout/cli/test_examples.py`
to generate disposable IDs and exercise these examples. The deliberately
failing fixture checks process execution only.

## Deterministic regression cases

Run these pytest references relative to `tests/review_scout/`.

- T1 `evidence/test_excerpts.py::test_t1_and_delete`
- T2 `evidence/test_join.py::test_join[T2]`
- T3 `evidence/test_join.py::test_join[T3]`
- T4 `evidence/test_selection.py::test_staged`
- T5 `analysis/test_observations.py::test_t5`
- T6 `analysis/test_observations.py::test_t6`
- T7 `analysis/test_observations.py::test_t7`
- T8 `analysis/test_claims.py::test_t8`
- T9 `analysis/test_findings.py::test_t9`
- T10 `analysis/test_observations.py::test_t10`

## Experimental profile review

The deterministic examples above describe the offline default. The private wheel
shares configuration and chat transport through `scout_core`. Existing
engine tables in $CODE_SCOUT_HOME/config.toml work without aliases. Built-ins
fast, reasoning and sub select fast.model, verify.root_model and verify.sub_model
respectively. An alias names one of those paths directly. For a disposable
home with a compatible local endpoint use this config.toml

```toml
[engines.fast.model]
model="quick"
base_url="http://localhost/v1"
[engines.verify.sub_model]
model="small"
base_url="http://localhost/v1"
[engines.verify.root_model]
model="demo"
base_url="http://localhost/v1"
[profiles.audit]
target="verify.root_model"
```

From a scanned repository with a staged producer and an unchanged caller,
run the following commands. Copy the bundle ID from plan into BUNDLE.
For claims.json use review-claims/1 with scope set to the review scope ID
and claims containing id, behavior, trigger, consequence, next and refs.
For the caller copy its context evidence ID, repo, side, path, inclusive
start and end and exact quote including line endings into a reference.
Keep the index and graph fixed throughout.

```sh
code-scout config profiles --format json
review-scout plan --staged --format json
review-scout context --staged --bundle "$BUNDLE" --format json
review-scout review --staged --profile audit --format json
review-scout review --staged --format json
review-scout review --staged --claims .git/claims.json --format json
```

--llm alone selects reasoning. Only opt in when the selected endpoint may
receive bounded evidence. Outside loopback add --allow-remote per invocation
and configure api_key_env on that target. One call shares the excerpt budget
across bundles (16,000 characters, 3,000 per file, ten units by default).
There are no retries or tools. On failure inspect deterministic observations
and rerun without profile flags as shown. Exit 0 means complete inspection,
1 incomplete (including unavailable inference or rejected claims), 2 invalid
input. Missing graph coverage stays unknown. Exact citations support leads
only. The host owns verification and approval.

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

Workspace indexes can contain source text. Exclude /.evidence-scout/ from Git.
Keep home state private even when sharing a checkout. CODE_SCOUT_HOME and
explicit Runner roots can relocate sensitive data.
Home storage holds private settings and Runner history.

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
