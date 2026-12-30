STORAGE_HELP = """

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

New Runner journals live in the resolved workspace. Home supplies global
config.toml defaults for each tool. Per key, built-ins < home < workspace <
explicit config < mapped environment < CLI (where supported).

```text
.evidence-scout/
    scout-runner/runs/<journal-uuid>/
        journal.sqlite
        verification/runs/<verification-id>/
    code-scout/verification/    # standalone checks
```

Start directly with `scout-runner run plan.json` in an interactive terminal
or attach with `scout-runner tui <journal-uuid>`. For example, US-01 attempt
1 can fail and attempt 2 pass. Inspect the accepted receipt's verification
ID for the final gate and the recorded attempt for its launch trace.
Historical journals may lack trace details. Stop writers, preview with
`scout-runner migrate-run <journal-uuid>`, then run
`scout-runner migrate-run <journal-uuid> --apply` to copy the journal.
Legacy evidence stays in its original store.

Indexes can contain source text. Track shared config.toml and scan config.yaml
without credentials. Ignore generated files selectively in .gitignore:

```gitignore
/.evidence-scout/scout-runner/runs/
/.evidence-scout/code-scout/verification/
/.evidence-scout/code-scout/code-scout.db*
/.evidence-scout/code-scout/graphify-out/
/.evidence-scout/*/cache/
/.evidence-scout/*/logs/
/.evidence-scout/*/locks/
/.evidence-scout/*/trajectories/
```
Keep home state private even when sharing a checkout. CODE_SCOUT_HOME and
explicit Runner roots can relocate sensitive data.
Home Runner partitions hold legacy history.

For workspace rollback stop all writers and set originals to the reported
Originals directory. Run only the lines for migrated tools from the repository
root with vacant .saved destinations and the legacy directories present.

```sh
mv .evidence-scout/code-scout .code-scout.saved &&
  mv -n "${originals:?}/code-scout/"* .code-scout/
mv .evidence-scout/factory .factory.saved &&
  mv -n "${originals:?}/factory/"* .factory/
```

For a migrated Runner partition set id to the hash shown above and restore
the private backup before launching the previous version.

```sh
mv ~/.evidence-scout/scout-runner/"${id:?}" \\
  ~/.evidence-scout/scout-runner/"${id:?}".saved &&
  mv ~/.local/state/scout-runner/"${id:?}".backup ~/.local/state/scout-runner/"${id:?}"
```
"""
