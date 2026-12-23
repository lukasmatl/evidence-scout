---
name: factory-spec
description: Synthesize approved product and architecture decisions into a versioned specification with stable acceptance criteria. Use when preparing an engineering handoff or revising its scope.
license: MIT
---

In planning mode write SPEC-*.md and its specification sidecar in the authorized specification directory, with companion criterion records. In advisory mode return the draft in chat. During managed execution refer scope changes to the decision owner. Keep implementation, tracker publication and verification outside this workflow.

Read the decision records, objective, relevant ADRs, constraint and verification maps, and previous spec revision. Identify the owner, approval version and scope of each input. A recommendation or existing implementation can explain a choice but cannot authorize it.

Compare obligations at the same public seam for the same actor and conditions. If scope remains open or two applicable decisions require incompatible results, stop synthesis. Cite the conflicting clauses or unanswered boundary, affected IDs, owner and smallest decision needed. Preserve the last approved revision. Resume only from a scoped resolution that identifies any superseded decision.

For each REQ-* record the actor, observable behavior, intended outcome, decision references, constraints, examples and non-goals. Link the approved interface and ADR or record the missing architecture link. Walk success, boundary and failure scenarios through the caller's entry point. Give each independently decidable observation an AC-* ID. Reuse IDs for the same obligation across revisions and retire removed IDs without reassignment.

For each AC record its parent requirements, setup, action, expected observation and exact success rule. Name the evidence to retain and who reviews it. Carry forward an approved gate ID and scope only where its assertions cover the criterion. Identify manual observations and evidence still missing. A planned test carries no execution credit.

Check every requirement reaches a criterion and every criterion traces back to an approved decision. Present the draft with revision identity, exclusions and evidence gaps for spec review. Record approval only upon an explicit owner answer covering that revision and criteria. For persisted artifacts bind Markdown bytes into each sidecar digest and link later revisions to their predecessor. Hand the approved identities to ticket planning.
