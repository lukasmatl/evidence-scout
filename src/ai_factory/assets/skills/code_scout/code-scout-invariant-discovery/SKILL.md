---
name: code-scout-invariant-discovery
description: Discover candidate invariants in retained snapshots and review exceptions before adopting rules.
---

# Discover invariants

Confirm the workspace, retained snapshot ID and directory with the caller.
Use the snapshot ID for A and replace src with the selected relative directory.

```sh
code-scout invariant discover --snapshot A --scope src --format json
```

Compare supporting sites with each exception. Cite paths and lines, distinguish
intentional exceptions from possible violations and report unknown coverage.
Keep inference optional. Treat suggestions as hypotheses.

Ask the maintainer to approve the exact rule and exceptions before adding it
to a rules file. With the approved file, replay the same snapshot using
`code-scout invariant check --snapshot A --rules invariants.json --format json`.
Report violations and unknowns separately. Gate changes require separate approval.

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
