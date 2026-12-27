---
name: factory-verification-design
description: Use during engineering planning to turn user-facing behavior into a verified feature map and executable acceptance gates before implementation.
license: MIT
---

Start from the agreed constraints and their owner decisions. Trace each user action from a documented invocation, route or control to its implementation. Record the source, entry point and affected repository. Identify the reachable surfaces separately, including any that require unavailable credentials, devices or services.

In planning mode deliver FEATURE-MAP.md, executable checks and the runner's proposed gate profile in the authorized project location. In advisory mode return drafts in chat. During managed implementation refer changes to the policy owner. Use a disposable candidate for design trials.

For each feature record its criterion IDs, prerequisites, launch command, readiness check, exact user input, expected observation and cleanup. Confirm the launched instance or CLI is usable from the intended checkout. Exercise the public interaction and assert the resulting output or state. For a persistent change read the same resource back through a user-visible path. Bound waits and clean up only resources the run created, including after failure. Retain the evidence separately.

Run each gate on a working control. Then seed a specific behavior defect in the disposable product and run the identical gate again. Inspect the failed assertion to distinguish the intended defect from setup or runner failure. Record both candidate identities, commands, observed outcomes and coverage gaps. Mark a feature verified only for its exercised surface and candidate.

Give the owner the map, scope, examples, executable commands, protected inputs and trial evidence. Keep the profile proposed until the owner explicitly approves the exact revision and scope. If an existing decision covers the unchanged profile and checks, cite it and identify any new material outside its scope. Freeze the reviewed policy using the project's runner. Bind each criterion to its profile, gate ID and repository. For Code Scout retain session, change, candidate, policy and run identities and check applicability before using a receipt. A change to a required expectation or gate needs a new review and admission.
