---
name: code-scout-git-history
description: Inspect recent local Git commits, file history and checkout status offline.
---

# Git history

Choose the exact selector from the local inventory.

```sh
code-scout repos list --workspace PATH --status --format json
code-scout repos history SELECTOR --workspace PATH --limit 20 --format json
```

Report checkout branch and dirty state separately from committed changes.
Cite commit IDs and changed paths. Use --path for a repository-relative file.
The first-parent limit (1–100) applies before filtering. Disclose shallow or
truncated history and missing refs. An empty window leaves older changes unknown.
Stay offline and skip fetches. Inference is optional.
For affected callers and tests use [impact review](../code-scout-impact-review/SKILL.md).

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
