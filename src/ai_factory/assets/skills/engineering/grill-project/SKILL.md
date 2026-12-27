---
name: grill-project
description: Interview an operator about a project decision, tracing current behavior and recorded rationale before asking for a choice.
license: MIT
---

Start with the statement, plan, product hypothesis, design question or spec. Restate the goal, scope and constraints. Use the relevant lens (product, business, strategy, architecture, specification, debugging or general decision). During managed Ralph execution, return the unresolved dependency for operator review and stop the interview.

Before each question, read the supplied artifacts and investigate the relevant project read-only within authorized paths. Locate the glossary for the owning context, applicable ADRs, constraints, implementation and tests. Cite the file and symbol or passage for current behavior. Cite the decision record for intent. If they disagree, describe both and identify the choice the discrepancy affects. With an available Code Scout index, use status to check freshness and scope, and static search to locate relevant files. Open the source behind a hit. For missing or partial coverage, inspect accessible files directly and say exactly what remains unknown. In a business-only discussion, use supplied evidence without a checkout.

Select the unresolved choice with the largest effect on the goal. State the supporting evidence or coverage gap, ask exactly one question, recommend an option and give its rationale and material downside. Wait for the operator. Record discoverable facts directly. Revisit dependent choices after an answer and park less consequential issues. If the operator pauses, offer a summary.

Keep a portable Markdown decision record in chat. For each stable question ID retain scope, alternatives, citations, recommendation, attributed answer or unresolved status, effect on earlier choices and downstream artifact references. Distinguish a confirmed choice from advice, an assumption and a deferred answer. Product approval requires an explicit operator decision. On resume, reload the checkpoint, check relevant evidence for drift and append a superseding revision for a changed choice.

Close with accepted and rejected options, material gaps, assumptions and the next appropriate skill. Draft scoped glossary wording for newly settled terms and an ADR proposal when a consequential tradeoff needs a rationale. Link each proposal to its decision and indicate what still needs approval. The deliverable is advisory chat output. Leave repository documents and implementation to their approved workflows.
