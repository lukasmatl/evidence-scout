---
name: spec-review
description: Use when a maintainer needs an independent review of a specification and its acceptance evidence plans before ticket export.
license: MIT
---

Return a Markdown spec review report in chat, in read-only audit mode. Work from the supplied specification, criterion records, product decisions and approved seams. Use a reviewer independent of the author when available. Start from the records themselves, without the author's assessment. State who reviewed which revisions and any limits on independence or coverage.

1. Establish the baseline. Identify the spec ID, revision, approval and digest. Check that approvals cover the presented content and that superseding decisions apply to the same scope. Request missing authoritative records when their absence prevents a conclusion.
2. Build a trace row for each requirement, from objective, decision and seam through stable requirement and criterion IDs to an evidence plan. Check coverage in reverse for orphaned criteria, extra behavior, duplicate IDs and stale references. Compare the Markdown, records and current decisions for drift.
3. For each criterion, identify the setup, caller action, observable result, success rule, evidence type and who reviews what. For a gate, check its identity and scope. Try a boundary case or counterexample that distinguishes two readings. Check whether overlapping rules prescribe incompatible outcomes. Record the consequence and cite the exact record behind each finding.
4. Give an export disposition. A missing evidence plan blocks export even for an approved spec. Pending execution of a complete plan is expected at planning time. If choosing a remedy changes product behavior or acceptance policy, return the specific choice to its owner and hold export for a decision. For a missing record, request that record before proposing a policy change. Clear the reviewed revision for ticket planning only when all required rows resolve, the baseline is approved and no blockers remain.

Include the trace, findings across completeness, testability, ambiguity and drift, disposition and what would close each blocker. Preserve approved requirements, IDs and approvals throughout review. A requested change needs explicit owner permission and a separately reviewed successor revision before it can support export. The report itself neither exports tickets nor accepts implementation.
