---
name: code-scout-preflight
description: Runs a Code Scout static search plus source inspection to assess whether a bounded implementation task is ready to begin. Use when the user or orchestrator explicitly asks for Code Scout preflight, implementation readiness, or a go/no-go evidence report.
---

# Code Scout Preflight

Read the [shared evidence rules](../code-scout-evaluate-evidence/SKILL.md#shared-evidence-rules)
before reporting claims or gaps. Use only that section for classification.

Preflight is a skill workflow, not a Code Scout CLI command. Keep it separate
from ordinary repository search.

## Establish the boundary

Record the requested change, target workspace, expected outcome, included and
excluded scope, unresolved decisions, and relevant data-handling constraints.
When supplied, also record session, change/attempt, and run identities; explicit
member IDs, roots, and editable/reference roles; the frozen policy/profile and
candidate/checkpoint identities; and protected-input constraints. Treat these as
bounded provenance and integrity context, not as permission to infer missing IDs
or begin a session. Dirty state, uncommitted work, and overlapping sequential
edits are normal observations, not readiness failures. Do not assess
repository-wide readiness for a bounded task.

## Run the Code Scout discovery pass

An explicit invocation of this skill requires at least one task-focused
`--engine static` query. Do not satisfy Code Scout preflight with `rg` alone.

Read `code-scout-cli` for index preparation and query syntax. If discovery
is blocked, state the exact limitation in the report and continue with direct
inspection.

Form the static query from the implementation goal and its domain concepts, not
from an already-known identifier alone:

```sh
code-scout -q "<task behavior, boundary, and domain terms>" --engine static
```

Use text output for an agent-readable pass and JSON only when the host requires
a machine-readable bundle. Record the query, scan status, warnings, and useful
starting points or no-match. Open at least one relevant returned file or cited
range before using it in the assessment. Static output remains a list of leads,
not readiness evidence by itself.

## Complete the evidence with direct inspection

After the required static pass, use the cheapest source for each remaining
unknown:

- `rg` for known identifiers, strings, imports, routes, and command names;
- another focused static query when vocabulary or location remains unknown;
- direct inspection for behavior, ownership, configuration, and tests;
- `graph inspect` only when index/extractor coverage affects the assessment;
- focused `fast` or `verify` only when direct inspection leaves a reasoning gap.

Collect evidence for the dimensions material to this change:

- target and owner located;
- relevant wiring, callers, routes, contracts, or configuration inspected;
- expected behavior and important failure paths identified;
- tests, fixtures, or examples located;
- project-defined validation commands located in repository metadata;
- unresolved product, architecture, permission, or environment decisions named.

Do not invent commands or install dependencies. A missing search result is
Unobserved unless direct inspection establishes absence.

Preflight does not open, resume, rebaseline, verify, finish, or otherwise
mutate a verification session. It does not claim that supplied gates passed, and
it does not treat a model explanation as an override of a recorded gate outcome.
For implementation questions, keep static discovery and source inspection even
when receipt identity is supplied: receipt evidence describes a historical
candidate, not the current code behavior.

## Assess readiness

Apply the shared classification to every material dimension. For each
contradiction, identify the conflicting sources and the decision it affects.

Return:

1. **Boundary** — change, outcome, scope, unresolved decisions, supplied
   identity/member-role context, and protected-input constraints.
2. **Code Scout discovery** — scan status, static query, warnings, and the leads
   inspected, or the exact reason Code Scout could not run.
3. **Evidence** — inspected file ranges and executed command results.
4. **Readiness** — Ready, Ready with named risks, or Not ready.
5. **Gaps** — the exact unsupported or unobserved links.
6. **Next step** — the smallest collection, decision, or validation action that
   would reduce the blocking uncertainty.

Reserve Not ready for a gap that materially prevents a safe implementation
decision. Never derive readiness from match counts, graph counts, warnings, or a
passing build alone. Do not add or invoke a `code-scout preflight` command.

## Shared storage


Each tool owns its directory. Keep private state outside version control.

```text
<workspace>/.evidence-scout/
    code-scout/
    factory/
~/.evidence-scout/
    code-scout/
    scout-runner/<SHA-256 of resolved workspace path>/
```

Explicit store paths override defaults. Read-only consumers should leave missing
directories absent. Stop writers and preview migration with
`python -m scout_core.migration --workspace .`, then repeat with `--apply`.
Keep the reported originals for rollback.

Workspace indexes can contain source text. Exclude /.evidence-scout/ from Git.
Keep home state private even when sharing a checkout. CODE_SCOUT_HOME and
explicit Runner roots can relocate sensitive data. Read-only lookup should
report missing evidence without initializing a store.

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
