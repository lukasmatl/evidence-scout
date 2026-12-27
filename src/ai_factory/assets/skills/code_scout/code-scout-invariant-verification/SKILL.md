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
