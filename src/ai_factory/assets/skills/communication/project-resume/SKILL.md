---
name: project-resume
description: Use on explicit request to recover where an approved project or active task stopped after an interruption and identify its supported restart point.
license: MIT
---

Return a draft resume brief in chat, in advisory mode. Start with the named project and task. Use its approved plan revision, operator decisions, scheduler record and handoff. Ask for the relevant record when the target is ambiguous. Limit inspection to the supplied workspace.

1. Reconstruct the authorized outcome, scope, task status, completed work and first unfinished step. Attribute each approval to its decision maker and record revision. Keep proposals, observations and unknowns distinct. A later handoff can report a decision but cannot grant approval.
2. For managed work, copy the recorded session, change, admission checkpoint and task before-checkpoint IDs verbatim. Compare the attempt status, project, task, member roles, workspace and frozen policy with retained state. With Code Scout available, inspect the supplied IDs using the following read-only commands in the recorded workspace. Substitute the actual values. Otherwise use supplied inspection output, label its source and request any missing corroboration.

       code-scout change session show SESSION_ID --workspace WORKSPACE --format json
       code-scout change show CHANGE_ID --workspace WORKSPACE --format json
       code-scout change evidence RUN_ID --workspace WORKSPACE --format json

3. For each claimed pass, match the receipt's run, session, change, criterion, gate, scope, policy and candidate to the task and observed current candidate. Report historical outcome and present applicability separately. Missing observations stay unknown. For projects outside Code Scout, record that managed identities are inapplicable only when the project record establishes this.
4. Give the restart point and its evidence. For an active, consistent attempt, identify the next authorized action under the same IDs. For a missing, closed, abandoned or contradictory attempt, report the exact conflicting values and sources or missing record, the affected action held, and the smallest read-only check or operator decision that would resolve it. Never select an attempt by recency or infer a checkpoint from HEAD.

Stop at the brief. Preserve the baseline, retained evidence, approvals and scheduler state. Do not start a session, reopen an attempt, run a gate or execute the proposed next action.
