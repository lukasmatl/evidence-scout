# Factory guide

## Setup

Resolve each logical repository through workspace.json from the workspace parent.
Read the cited repository instructions in knowledge/README.md. Confirm the runtime,
lockfile and dependency setup with the owner before installing anything.

## Start

Use the repository's documented launch procedure after the owner confirms the
command, prerequisites, ports and service dependencies. See the declared launch
signals in the knowledge guide.

## Test

Choose the owner-approved check and expected observation. Review the cited scripts
and their lifecycle hooks before running them. Record the exact invocation and
candidate revision, the observed result and any coverage gaps.

## Cleanup

Stop services started for the check. Remove only disposable artifacts created
for that run. Preserve existing files and owner changes.

## Escalation

Stop and tell the owner when scope changes, prerequisites are missing or a check
cannot be interpreted. Include the affected repository, evidence and blocker.

## Handoff

Share the criterion ID, base and candidate revisions, check command, failing and
passing observations, suite result, artifact references, repair count and gaps.
Keep credentials, absolute bindings and raw logs private. Execution is disabled
in this preview.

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
