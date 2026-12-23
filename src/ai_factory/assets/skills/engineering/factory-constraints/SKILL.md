---
name: factory-constraints
description: Use during planning when maintainers want agreed engineering limits expressed as measurable criteria and a reviewable verification profile.
license: MIT
---

Read the operator decisions, approved seams, existing checks and known baselines. Identify who agreed to each limit and why. Ask for the missing choice when a threshold, exception or scope is undecided. Keep proposed and measurement-only rows outside the required profile until approved.

In planning mode prepare CONSTRAINTS.md, a runner-native gate profile and a criterion-to-gate map in the authorized planning location. In advisory use return the drafts in chat. During managed execution consume the frozen policy and escalate proposed changes to its owner.

For each criterion give a stable ID, decision reference, observable behavior, units, comparison including equality, applicable repositories, cases, exclusions and cost tier (fast local, integration or release). Specify the expected observation for each case. Map the criterion to the exact profile, gate ID, scope and executable command. Explain when the gate runs, its required coverage and what a pass establishes. Record any manual or missing observation separately. Choose the cheapest structural check that exercises the agreed public seam.

Review the profile with its owner before admission. Identify the reviewed revision or digest and bind the selected repositories, check programs, expected results and input fixtures to it. Demonstrate a passing boundary and a deliberate violation with the same check. Treat missing cases, runner errors and skipped checks as incomplete or failed evidence. Record actual outcomes separately from proposed tests.

Protect the policy, checker and mapping from implementation edits. Reject lowered thresholds, narrowed scope, substituted commands, new suppressions and missing assertions. An exception needs an owner, reason, scope, expiry and explicit decision. For an approved change preserve the prior version, review the replacement and admit a new frozen profile. Hand verification the approved profile identity and mappings. Require receipt evidence matching candidate, policy, gate and scope before crediting a criterion.
