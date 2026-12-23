---
name: factory-design
description: Use when a proposed change needs domain vocabulary, state transitions and rules that can be checked before choosing an implementation seam.
license: MIT
---

Return a draft Markdown domain design in chat. Work read-only from supplied evidence or available project files. Start with the decision under discussion and its scope. Read the relevant glossary, decisions, callers and examples. Cite the passage supporting each existing rule. Label proposed behavior, conflicts and missing evidence explicitly. Ask the operator only for choices the evidence leaves open.

Define each domain term within its owning context. Identify what distinguishes one entity or request from another. Describe the starting state, possible states and the data each requires. For each event, give the prior state, guard, next state and result visible to the caller. Include rejected inputs, invalid transitions and the effect a rejection has on stored state. Treat uncertainty about a remote outcome explicitly when relevant.

State each invariant as a claim someone could falsify. Walk through a normal example, a boundary and a failure using concrete inputs and expected observations. For a fixed case, specify a single example check. For a rule over many inputs, describe a property, its input domain and its oracle. When correctness depends on event ordering, propose a bounded model with initial state, actions, interleavings and a forbidden observation. Explain which risk each check covers and record its execution status.

Close with the proposed boundary through which a caller or test could observe these rules. Name the decision the architect needs and carry forward the evidence, scope and exact operator approval status. Only identify a seam as approved when the operator explicitly approved that seam. Leave implementation, file edits and verification runs to a separately authorized step.
