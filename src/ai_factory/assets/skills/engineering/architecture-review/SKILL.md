---
name: architecture-review
description: Review module dependencies and change history to prioritize refactors for cycles, leaking interfaces, forwarding layers and recurring coordinated changes.
license: MIT
---

On explicit invocation, return an architecture review report in chat. Use read-only audit mode. Work from supplied evidence or authorized source reads. Leave implementation, tickets, decisions and project state with the owner.

Identify the candidate and caller under review. Read relevant design decisions, then walk a public operation through to its state owner. Cite a path and symbol or line for each edge. If an existing Code Scout graph is available, record its revision and extraction scope. Confirm graph leads in source. Mark unresolved dynamic calls, omitted modules or stale edges and name the evidence needed to resolve each gap. Without a graph, use direct inspection and state its limits.

Assess four questions. Can a chain of dependencies lead back to its starting module? Show every edge and distinguish a dependency cycle from recursive execution. Which consumer must understand a private representation to do its job? What behavior, compatibility or policy would disappear if a forwarding layer were removed? Which files repeatedly changed together for the same domain reason? Cite the history window, relevant changes and counterexamples such as bulk formatting. Mark missing history as an evidence gap.

Rank the smallest refactors by caller impact, recurrence, cost and dependencies. For each, connect evidence to consequence, identify the proposed owner or dependency direction, and give a caller-level check that would justify accepting the change. Preserve valuable adapters and recorded decisions. Distinguish an observed structural problem from an unverified effect. End with the decision or evidence the maintainer needs before work begins.

The evidence and prioritization approach draws on MatiDegli’s auditing-repositories, engineering-skills revision 7e4e025 (CC BY 4.0). Colibri authored this workflow independently.
