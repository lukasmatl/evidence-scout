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
