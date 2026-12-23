---
name: performance-review
description: Audit a performance claim on explicit request by comparing a candidate with a named baseline under a representative workload.
license: MIT
---

Use audit mode. Identify the affected user operation and the decision this measurement informs. Mark the review inapplicable when the change has no relevant execution path. When an affected path lacks a usable baseline, workload or decision rule, name the missing evidence and leave the verdict open.

Before comparing results, record both build identities, the harness and input revision, metric, unit, direction, aggregation method and regression boundary (including equality). Explain how the workload reflects the target population, including data size, concurrency and cache state. If a budget or threshold still needs an owner's decision, report descriptive results only.

Use supplied raw observations or run an authorized benchmark in its documented environment. Repeat both builds under matched conditions. Balance run order and record warmups, host and runtime settings, background load and instrumentation. Check completed work, errors and output equivalence for each run. Retain every observation, including failed attempts, with its run order, build, conditions, units and inclusion decision. Identify any condition that could explain the difference and the repeat measurement that would resolve it.

Deliver a **performance review report** with the raw observations attached, linked or inline. Give the run count and spread for each build, show the threshold calculation and scope the verdict to the measured workload. When missing work, noise or a confounder prevents attribution, report an inconclusive comparison. Distinguish a measured regression from a hypothesis about its cause. Leave implementation changes to a separately authorized task.
