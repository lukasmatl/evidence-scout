---
name: code-scout-repo-discovery
description: List local repositories, select a checkout or explain repository purpose with source citations.
---

# Repository discovery

List checkouts before choosing a repository.

```sh
code-scout repos list --workspace PATH --format json
code-scout repos show SELECTOR --workspace PATH --format json
```

Copy the exact selector from list. For ambiguous names, show candidate roots
and ask the caller to choose. Report discovery limitations.
Cite each purpose statement with its package metadata or README path and
line range from descriptions. Show conflicting descriptions and mark missing
purpose unknown. Use local evidence directly. Inference is optional.
For index freshness or setup use [workspace readiness](../code-scout-workspace-readiness/SKILL.md).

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
