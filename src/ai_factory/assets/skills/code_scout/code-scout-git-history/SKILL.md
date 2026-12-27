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
