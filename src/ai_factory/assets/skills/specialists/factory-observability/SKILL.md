---
name: factory-observability
description: Plan telemetry on explicit request when a service change, rollout or product decision needs observable evidence.
license: MIT
---

Use planning mode. Identify the change, eligible population, decision owner and decision that measurements could alter. If the change has no relevant runtime or product outcome, explain why this specialist is inapplicable. If the decision matters but data is unavailable, name the missing observation and how to obtain it.

Deliver an **observation plan** in the response or requested planning document. Bind each observation to a release, cohort, time window and source. Mark supplied readings separately from proposed instrumentation.

- Choose structured events for consequential transitions. Specify event names, emission points and an allowlist of fields. Define counters or distributions with units, bounded dimensions and denominator. For traces, identify spans across the critical handoff, correlation scope and sampling policy. Explain any signal omitted.
- Define a product outcome at the point of user value. Specify eligible units, deduplication, maturation time and how missing outcomes affect interpretation. Compare with a baseline observed under comparable conditions.
- Write the alert as a testable predicate including comparator, window, minimum volume and behavior on missing data. Identify the responder and requested action. State whether thresholds are proposed or approved.
- Minimize collection across events, labels and span attributes. Specify prohibited fields, access and retention. Use ephemeral correlation when needed and keep high-cardinality identifiers out of metrics.
- For rollback, identify who decides, how exposure removal will be measured and what evidence will show recovery. Follow work accepted during the canary through its terminal outcome. Record outstanding observations and their next review time.

A plan confers no authority to collect telemetry, page responders, change traffic or roll back a release.
