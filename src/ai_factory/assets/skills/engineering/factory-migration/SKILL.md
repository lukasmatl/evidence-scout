---
name: factory-migration
description: Execute a scoped contract migration across callers, verify mixed-version behavior and rollback where required, and retire the old interface at the approved boundary.
license: MIT
---

For the managed branch, before reading admission, reserving evidence paths or editing, run `node packages/core/dist/skill-tools.js require-code-scout factory-migration` from the Factory root. On `CODE_SCOUT_REQUIRED`, stop and report the installation guidance. Repeat the check before each dependent lifecycle step. A successful prerequisite check establishes executable availability only. Continue with the existing admission and approval checks.

For an explicitly authorized local migration, confirm the writer, starting revision, approved paths and evidence destination before editing. Inventory callers, exercise compatibility and rehearse approved reversal using local repository commands. For a managed story, Code Scout admission and managed begin/resume are required to resolve the writer, active change and before-checkpoint before editing. Block the managed operation if unavailable. Preserve dirty work and stay within the approved product and test paths. If the assignment covers only one stage, report its result and the outstanding stages.

1. **Establish the contract.** Inventory callers, deployed versions, persisted data and externally bound entrypoints. Record which combinations must work, including error behavior and effects, and exercise the old public interface for a baseline. Identify missing consumer evidence and name who can supply it.
2. **Choose the transition.** Switch a closed, jointly released set of callers together when the change and its reversal fit one verified boundary. Use expand–contract for mixed deployments or a wide change whose caller batches cannot land independently otherwise. Record the dependency that justifies overlap, its approved scope, owner, sunset checkpoint and removal test. If approval expires with callers outstanding, stop and return the decision to the owner.
3. **Migrate at verifiable boundaries.** For overlap, introduce the compatible provider before switching consumers. Exercise supported old/new readers and writers, including pre-existing records. Where data moves, reconcile concurrent writes and check a resumed backfill. Move bounded caller batches and capture their public outcomes. Halt on the first incompatible combination.
4. **Rehearse reversal.** Specify the failure trigger, last reversible stage and action that restores the prior caller. Probe it with data written since cutover. Before destructive cleanup, verify the approved recovery path for that boundary or hold cleanup and report the gap.
5. **Contract and verify.** Require evidence covering every supported consumer and the agreed removal condition. Remove superseded interfaces, adapters, switches, stale configuration and obsolete examples within scope. Recheck the surviving public contracts and stored effects on the cleaned candidate. Keep compatibility assertions for any still-supported version.

Return a migration record in the story evidence channel. Identify story, criterion, change, candidate and checkpoint. For each stage give its callers, command or observation, expected and actual outcome, rollback point and disposition. Include temporary-layer authority and expiry, cleanup evidence and any blocked consumer or owner decision. Submit the record for independent verification.

For local work, record the authorized assignment and observed revision instead of managed session, change or checkpoint IDs. Label native gate and managed review requirements as outstanding until independently satisfied.
