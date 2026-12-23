---
name: factory-compound
description: Turn a recurring, evidenced engineering failure into a scoped prevention check and a versioned lesson. Use when a maintainer explicitly requests a recurrence review or refresh of an existing lesson.
license: MIT
---

Work in maintenance mode under an explicit maintainer assignment. Identify the affected caller, the proposed policy or skill owner, and the decision that authorizes investigation. Keep experiments in a disposable copy. Preserve the active session’s frozen gates and historical verdicts.

1. Locate the original observation and a recurrence. Record each source, candidate and diagnostic, and distinguish a seeded replay from a historical event. Identify the common failure fingerprint and explain how the current check admits the defect. If the evidence only supports a hypothesis, record the missing observation and stop before proposing it as an established cause.
2. Read existing lessons and enforcement at the affected boundary. If the instruction already exists, find where a caller can bypass it. Propose the smallest structural change that observes the required behavior there. Give the check a specific diagnostic, scope and owner.
3. Reproduce the old check accepting the seeded defect. Freeze the proposed check and run it against the same defective caller and a conforming caller under identical conditions. Retain the command, candidate and check identities, expected and actual outcomes, exit status and diagnostic. A harness failure or rejection of the conforming caller leaves the proposal unproven.
4. Save a draft LESSON Markdown and artifact-v1 JSON pair in the project's lessons directory. Include failure_fingerprint, supporting_evidence, root_cause, corrective_mechanism, test, scope, owner and review_date. Record source provenance, bind the Markdown bytes and sidecar content by digest, and validate the pair. For a refresh, preserve the earlier revision and bind its digest as the predecessor.
5. Present the replay and proposed change for separate maintainer approval. Record the decision against the exact revision before adopting the change for subsequent sessions. Report the scope of the replay and any untested paths.
