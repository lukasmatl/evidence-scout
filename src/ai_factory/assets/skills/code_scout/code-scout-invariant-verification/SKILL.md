---
name: code-scout-invariant-verification
description: Check approved invariants against retained snapshots and compare bypasses and coverage loss.
---

# Verify approved invariants

Confirm the workspace, approved rules file and retained snapshot IDs. Replace A
with the baseline and B with the target. Use the same rules for both commands.
These deterministic checks require no inference. Keep inference optional.

```sh
code-scout invariant check --snapshot B --rules invariants.json --format json
code-scout invariant diff --from A --to B --rules invariants.json --format json
```

Cite rule IDs and locations for new and existing bypasses. Report new unknowns,
lost file coverage and baseline uncertainty separately. A removed site alone
does not prove a fix. Report coverage loss even when a bypass takes precedence.

Read exits in priority order. Exit 2 indicates invalid input or integrity failure,
1 a target bypass, 3 incomplete coverage, unknowns or no sites, and 0 a complete
clean target check. Route task receipts and frozen gates to
[Change verification](../code-scout-change-verification/SKILL.md).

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
