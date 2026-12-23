---
name: factory-architect
description: Use when maintainers need to agree on a module boundary, caller contract and observable test seams before implementation.
license: MIT
---

Return a draft Markdown architecture decision record (ADR) in chat. Start with the caller's task and a concrete call. Read supplied design decisions, relevant callers, types and existing tests where available. Cite evidence for current behavior, approved scope and constraints. Identify missing consumers or deployment evidence and explain how that limits compatibility claims.

Sketch two materially different ways the caller could complete the task. For each, trace the calls and identify who owns each mutable fact, which component can change it, which way source dependencies point and what callers must know. Prefer a small public interface that hides substantial policy or coordination. Weigh the cost of migration, failure handling and misuse against the benefit of the extra boundary.

Recommend one sketch. Specify input and result types, identity, validation, state representation and owner. Describe observable outcomes on success, bad input, failure and retry. For shared state explain how competing calls preserve the invariant. Trace each known consumer across the change. Describe any adapter, rollout order or evidence needed before retiring an old contract.

Close the ADR with consequences, open decisions and a seam decision for implementation and tests. For each seam give its exact contract, scope, caller-visible examples and expected results. Name the operator decision that approved it or request explicit approval and mark it pending. Changed contracts need a fresh decision. Carry only explicitly preapproved seams into the implementation handoff. Keep the ADR advisory and leave code, tickets and test execution to their authorized workflows.
