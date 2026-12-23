---
name: accessibility-review
description: Audit accessibility on explicit request for a user-facing journey, with criterion-level findings from automated, keyboard and screen-reader checks.
license: MIT
---

Use audit mode and deliver an **accessibility review report**. Identify the candidate, changed surface, users' task and states in scope. If the change cannot affect a user-facing path, record the reason it is inapplicable. If the path exists but cannot be exercised, record the evidence gap.

Use the project's declared standard, version and level, or state the criteria selected for this review. For each applicable check record its criterion ID and name, build, state, method, environment, expected behavior, observation and result. Keep the report as the only write.

Run available automated checks on the relevant states and retain the rule IDs, tool version, diagnostics and coverage. A failed scan or an inaccessible state leaves its checks unverified. With keyboard alone, follow the journey through activation, errors and recovery. Trace focus order, visibility, escape and restoration where relevant. With an available screen reader, name the reader/browser pair and inspect names, roles, navigation and announcements during changes. Record the keys and actual speech or observations. Use supplied session records when reviewing captured evidence and identify them as such.

Report each reproduced barrier with its user impact, replay steps, suggested repair and a targeted retest. Scope successful observations to the tested interaction. Distinguish an unavailable environment or untested state from an inapplicable criterion and explain what would close each material gap. A passing rule, accessibility-tree snapshot or partial manual review cannot establish universal WCAG conformance.
