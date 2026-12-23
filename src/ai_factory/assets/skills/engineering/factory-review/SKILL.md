---
name: factory-review
description: Audit a specific candidate against its approved acceptance criteria and applicable repository standards, then corroborate and rank the findings.
license: MIT
---

Return a Markdown review report in chat. Both passes are read-only. Preserve the product, index, tests, policy and session state. Run safe local probes on a disposable copy of the exact reviewed bytes.

Identify the base and candidate by immutable revision, retained checkpoint or content digest. Collect the scoped diff and matching caller bytes, approved criterion IDs, applicable standards with paths, and any retained repair history. Identify missing inputs as coverage gaps.

Give a fresh reviewer context to each axis where the host permits. Supply each with the identified candidate, its own remit and source evidence. Withhold writer conclusions and the other pass's findings until both return. If isolated contexts are unavailable, perform two separate passes and disclose the shared context. A missing reviewer result leaves its coverage open.

- **Spec review.** For each approved criterion trace the public entry point and boundary behavior. Record the expected and observed outcome, source location and evidence still needed.
- **Standards review.** Trace applicable written rules to changed code. Cite the rule, scope, location and actual consequence. Distinguish an optional improvement from a violation.

For each alleged defect try the smallest discriminating consumer case, including a counterexample to the reviewer's premise. Record the command, candidate, exit and decisive output. When execution is infeasible, cite the caller and implementation chain, assumptions and blocker. Reviewer agreement alone supplies no corroboration. Rank reproduced and strongly evidenced bugs by consequence. Retain disputed, contradicted and unproven claims with their evidence and disposition. Request a repair only for a supported finding within scope.

Read retained diagnosis attempts before recommending further work. Compare the stable failure fingerprint (criterion, gate, scope, case, exit and diagnostic) separately from each candidate identity. An identical candidate/failure replay merits no new attempt. For a changed candidate with unchanged failure, challenge the causal premise and identify a discriminating check. At the frozen repair limit or on repeated absence of new evidence, report blocked, stop and escalate with the attempts, unresolved premise and decision needed. This review cannot grant another attempt.

Report the comparison and reviewer context, separate **Spec** and **Standards** results, ranked supported findings, disputed/unproven findings, and disposition with remaining coverage and budget. A local probe supplies evidence only for the case exercised.
