---
name: runner-story
description: Implement one authorized story within an existing Scout runner attempt.
license: MIT
---

Read the supplied story, editable paths, protected inputs, skill constraints and acceptance map. If the assignment is incomplete or inconsistent, report it as blocked before editing.

Use the controller’s existing session and change IDs for read-only inspection. Never start another attempt, invoke a runner recursively or call the factory-story Node helper. Reproduce the failure and make the smallest scoped change. Follow repository conventions and test real behavior.

Run only permitted targeted checks. Never alter protected gates, lifecycle state, approval data, task completion flags or Git history.

Summarize edits, observed checks, omissions and blockers concisely. The controller verifies independently and decides acceptance.
