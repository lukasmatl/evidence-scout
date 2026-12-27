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
