---
name: factory-compliance
description: Audit how a candidate implements its approved specification and trace each requirement to source and observed behavior.
license: MIT
---

On explicit invocation, use audit mode and write a spec-to-code compliance report. Limit the claim to the supplied specification. Include regulatory requirements only when the requester explicitly identifies their scope and authoritative clauses.

Identify the approved spec revision, candidate revision or digest, and caller or environment in scope. Inventory every requirement ID, including exclusions with reasons. Split compound clauses by behavior while retaining the parent ID. Where intent is ambiguous, record the question for the spec owner.

For each clause record its expected result, implementation path and symbol or lines, and the actual observation or gate. Trace enforcement through the public caller. For gate evidence identify the run, gate, scope, candidate and diagnostic or observed output. Check that the gate exercises the clause and matches the candidate. When available use Code Scout citations to locate source and receipts to establish historical outcomes and current applicability separately.

Assign one disposition per scoped behavior:

- **Implemented** when source demonstrates the rule and behavioral confirmation is pending.
- **Verified** when an applicable observation meets the exact expectation.
- **Unobserved** when the available evidence cannot establish implementation or behavior. Identify the missing source, prerequisite or observation.
- **Contradicted** when attributable source or observed behavior conflicts with the clause. Cite the conflicting result and its consequence.

Check apparent conflicts against the actual inputs, boundary and caller. A broken harness or unrelated passing gate cannot settle a clause. Retain conflicting or historical evidence with its scope. Summarize coverage by disposition and give the smallest follow-up check or owner decision for each open item. Limit writes to audit evidence and the report.
