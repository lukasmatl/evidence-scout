---
name: factory-mode
description: Route an AI Factory request by its requested deliverable, write authority and Ralph assignment. Use when choosing how to approach factory work.
license: MIT
---

Return a short route note in chat before handing off. Name the mode, requested output, authorized scope (including the assigned ID when present), selected canonical skill and inputs needed now. Give the reason for the choice or the specific missing prerequisite. The router itself has advisory authority.

| Requested outcome | Mode and handoff |
| --- | --- |
| Understand a decision or compare alternatives | Advisory. Give advice in chat. For an interface decision consult factory-architect with the affected caller and decision constraints. |
| Create or revise an authorized planning artifact | Planning. Choose the owner of the artifact, such as factory-spec for a versioned specification. Give it the approved decisions and destination. An unapproved proposal stays a draft. |
| Change product behavior or execute an assigned verification gate | Managed execution. Hand the existing Ralph assignment to factory-story with its exact ID, scope, session and approved mapping. If the assignment, admission inputs or handler are missing, report the gap and stop before edits or gates. |
| Inspect an existing candidate or evidence and report findings | Read-only audit. Use factory-review for criteria and standards, or factory-impact for downstream caller impact. Identify the comparison and applicable criteria. Return findings without repair. |

Use the installed skill descriptions to choose the smallest applicable entrypoint. Open its full instructions only when needed and follow only references that resolve a question in the current request. A route may need no leaf. If a necessary skill is unavailable, name it and the resulting limitation. For mixed requests, distinguish each deliverable and its authority. If permission to change state is unclear, give the read-only result and identify the decision needed to proceed.

Ralph owns assignment and iteration. A ready ticket, suggested follow-up or previous pass grants no authority to select work. Never pick another story, order a backlog, run a nested runner, update the tracker or emit runner completion from this router. Return control at the boundary of the supplied assignment.
