---
name: factory-diagnose
description: Investigate a reproducible defect in an admitted engineering story, test its cause and retain a bounded repair history across interruptions.
license: MIT
---

For the managed branch, before reading admission, reserving evidence paths or editing, run `node packages/core/dist/skill-tools.js require-code-scout factory-diagnose` from the Factory root. On `CODE_SCOUT_REQUIRED`, stop and report the installation guidance. Repeat the check before each dependent lifecycle step. A successful prerequisite check establishes executable availability only. Continue with the existing admission and approval checks.

For an explicitly authorized local diagnosis, confirm the story, writer, revision, write scope, frozen expectations and evidence destination. Reproduce, minimize, probe and run repository checks locally. For managed execution, Code Scout admission and managed begin/resume are required to confirm the exact story, session, change and task-before checkpoint before edits. If unavailable, block the managed operation. Preserve dirty work. A lost mapping, unresolved repair or missing approval requires operator intervention.

Keep a diagnosis record in the authorized local evidence directory per assignment, or in the adapter's workspace state directory per managed change. The admitted writer owns this record. Persist updates atomically. Retain the identity above, criterion, budget (default three product repair attempts unless the operator sets another), attempts consumed and ordered observations. Read it on resume. Reserve each attempt durably before editing. Reconcile an interrupted reservation with checkpoint and candidate evidence before proceeding. Never reset the count on restart.

1. Reproduce through the caller's entry point. Record command, inputs, expected and actual behavior, exit status, gate ID and repository scope. Preserve the run ID for a native gate or label a local observation explicitly. Separate setup errors and cancellation from a demonstrated assertion failure.
2. Remove inputs or steps one at a time until a smaller case still shows the same defect. Include a passing neighbor. Trace both from input to the first decision where observed state diverges from the contract.
3. Before editing, state the suspected mechanism, a competing explanation and an observation that distinguishes them. Run the probe and record its prediction and result. If it contradicts the hypothesis, revise it before reserving a repair.
4. Record candidate identity separately from a stable failure fingerprint. Use a digest of a fixed encoding of criterion, gate, scope, failing case, exit status and decisive diagnostic. Remove only volatile values such as temporary paths. Keep raw evidence. Compare with retained history before another run or repair. An identical candidate/failure pair blocks further retries. A changed candidate with the same failure requires a new discriminating premise check. Stop on repeated absence of new causal evidence or exhaustion of the budget. Persist blocked status, reason and the evidence or operator intervention needed to resume the same change.
5. Repair the demonstrated cause within the authorized paths. Rerun the minimized and original cases, passing neighbor and affected regression suite with the same expectations. Record changed paths, candidate and checker digests, commands and results. Remove temporary probes. Give the diagnosis record to independent review and frozen verification with outstanding gaps explicit. Leave acceptance to the verifier.

For local work, record the authorized assignment and observed revision instead of managed session, change or checkpoint IDs. Label native gate and managed review requirements as outstanding until independently satisfied.
