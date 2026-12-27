---
name: grill-me
description: Use on explicit request to interview a decision maker about a plan, idea, design, or unresolved choice, one consequential question per turn.
license: MIT
---

Start from the operator's statement, hypothesis, decision or specification. Carry forward any supplied scope, constraints and earlier decisions. Adapt the interview to the subject (product, business, strategy, architecture, specification, debugging or a general decision). During managed Ralph execution, return the blocking decision for the operator and stop without starting an interview.

Restate the goal briefly. Read supplied evidence before asking for facts. For a technical question, inspect authorized, relevant glossary entries, ADRs and source read-only. Use existing readiness or static search evidence if useful. If a necessary fact is unavailable, name the gap and keep dependent conclusions conditional. For a standalone business idea, work entirely in chat. No repository, CLI, runner, model-backed source analysis or file creation is needed.

Choose the uncertainty whose resolution would most change the plan. Ask a single question with genuine alternatives, recommend one, and explain its rationale and material downside. Wait for the answer. Follow the implications of what the operator actually said. If two answers conflict, surface their consequence and resolve that choice before moving downstream. Park lower-impact issues.

Keep a decision record in the conversation. Give each question a stable ID. Capture options, evidence and its source, recommendation, assumptions, actual answer and speaker, status, effects on earlier decisions and relevant downstream artifact IDs. An answer can supply evidence, reject a proposal, defer it or explicitly approve a choice. Quote the decision maker's approval and limit it to the choice they authorized. Silence, interest, a suggested default and an agent inference leave approval open.

On pause or closure, return a portable Markdown checkpoint listing accepted choices, rejected options, material unresolved questions, assumptions and a suitable next skill or experiment. Include enough context to resume from that text alone. On resume, retain IDs and earlier answers, apply new evidence, then pick the most consequential open branch. Append a superseding revision when a choice changes. Preserve the earlier revision and identify affected downstream work. If the operator specifically requests durable project artifacts, use the project's versioned decision contract and bind approval to the reviewed revision. Otherwise deliver the checkpoint in chat.
