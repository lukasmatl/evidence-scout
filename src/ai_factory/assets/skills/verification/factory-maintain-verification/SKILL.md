---
name: factory-maintain-verification
description: Audit a project's verification harness and feature map against the current source, approved expectations and observed product behavior.
license: MIT
---

On explicit invocation use audit mode. Write a verification maintenance report and supporting observations. Identify the candidate, map, harness, frozen policy and decision owner. Use digests or revisions so another maintainer can recover the comparison.

**Read the source first.** Inventory public entrypoints and compare them in both directions with the feature index, individual descriptions and harness recipes. Check for duplicate, missing and retired entries. For each feature cite the implementation, approved expectation and a public action that can confirm it. If available, inspect the selected Code Scout task or session snapshot and impact to find changed callers. Record its scope and coverage gaps. Historical results describe their captured candidate.

**Drive the candidate.** In an isolated environment exercise each mapped and newly discovered feature, including apparently unchanged features. Record the command or action, input, exit or visible result and relevant side effect. For a failed recipe, check the environment and exercise the same capability independently through the supported public interface. Preserve diagnostics before cleanup. Record any unreachable feature, attempted action and missing prerequisite.

**Decide per feature.** When the independent drive meets the approved expectation, a failed recipe identifies a harness repair. A supported behavior missing or misstated in the map calls for a map correction. When the public drive violates the approved expectation, report a product defect and preserve the failing check. If evidence conflicts or intent is unknown, leave the finding unresolved.

Report source and live coverage, discrepancies, evidence, proposed repairs and remaining blockers. Keep product, harness, map and policy unchanged during the audit. Route policy proposals to the designated owner with the exact rule, scope, rationale and impact. Only an explicit decision covering that revision authorizes a separate change. Preserve the old policy and receipts, version the successor and rerun affected checks against the identified candidate before claiming it passes.
