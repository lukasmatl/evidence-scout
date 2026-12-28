---
name: code-scout-evidence-question-docs
description: Save a cited Markdown document about current architecture or behavior from inspected source, or a receipt-only question from stored verification evidence. Use when the user requests a durable document in either case.
---

# Evidence Question Docs

Read the [shared evidence rules](../code-scout-evaluate-evidence/SKILL.md#shared-evidence-rules)
before reporting claims or gaps. Use only that section for classification.

Produce a concise document whose important repository claims are supported by
inspected source or, for a receipt-only question, validated stored execution
evidence. Code Scout helps locate evidence; it is not itself the proof.

## Investigate

1. Define the question, target workspace, intended reader, and document path.
2. Select the evidence lane. For an architecture, behavior, or current-source
   question, read `code-scout-cli` before running Code Scout commands. For a
   receipt-only question, use read-only `change show`, `change session show`,
   and/or `change evidence` through change verification instead.
3. For receipt-only work, skip steps 4–7 and use the receipt checklist below.
   For current source, follow the CLI index preparation steps.
4. Run at least one question-focused `--engine static` query. Do not produce a
   Code Scout evidence document from `rg` alone. Record the query, scan status,
   warnings, and useful starting points or no-match.
5. Combine the static pass with `rg` for exact symbols, strings, imports, and
   filenames, including names discovered by Code Scout.
6. Open at least one relevant returned file or cited range, and open every
   source range used to support the answer. Trace only the callers,
   tests, configuration, and data flow needed for the bounded question.
7. Use a focused `fast` or `verify` query only if direct inspection leaves a
   genuine reasoning or coverage gap. Validate its answer against files.

For a receipt-only document, sufficient stored `show`/`evidence` output may be
used without initializing an index, scanning, or running gates. Cite receipt or
run ID, session/change identity, frozen policy, checkpoint/member scope,
required-gate outcome, integrity/completeness, and current applicability. State
historical and current claims separately. A new scan cannot refresh that
candidate identity, and graph-linked or inferred test candidates never become
execution evidence without a matching recorded gate receipt.

Static text output is sufficient; require JSON only when automation needs
structured results. Do not require graph inspection or a model-backed query for
an ordinary source-discovery documentation question. A static no-match is a
retrieval gap, not proof of absence. If the required evidence route cannot run,
state the exact reason in the document rather than silently substituting generic
search.

## Keep an evidence note

Before drafting, record only what the document needs:

```md
- Question and scope: ...
- Supported claims:
  - `path/to/file.ext:10-24` — what the inspected source establishes
- Validation or tests:
  - `path/to/test.ext:30-52` — behavior exercised
- Retained execution receipt (when applicable):
  - `RUN_ID` / session or change ID; policy; checkpoint/member scope; historical
    outcome; current applicability; integrity/completeness
- Inferences: ...
- Gaps or conflicting evidence: ...
- Code Scout discovery: query, scan status, useful leads or no-match
- Search metadata that affects trust: warning, failure, or model fallback
```

Search results without inspected source remain leads. Distinguish facts,
inferences, and unknowns. If evidence is weak, narrow the answer instead of
expanding it with guesses.

## Write the document

Default to this shape unless the user asks for another:

```md
# <Question as a title>

## Answer

<Direct answer with citations.>

## How it works

<Only the relevant flow, lifecycle, data path, or ownership model.>

## Tests and safeguards

<Relevant observed coverage or explicitly bounded gaps.>

## Gaps

<Unknowns, conflicts, stale evidence, and clearly labeled inferences.>
```

Use the user's destination when provided. Otherwise save under
`docs/evidence/` with a short lowercase slug. Return the path and verify that
each citation resolves to the stated source range or receipt.

Every behavioral claim needs a concrete file and line citation, a scoped
execution-receipt citation, or an explicit inference label. Mention
engine/provider metadata only when it affects trust in the answer. Do not expose secrets, private endpoint details, or raw
`.evidence-scout/code-scout/trajectories/` content.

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
