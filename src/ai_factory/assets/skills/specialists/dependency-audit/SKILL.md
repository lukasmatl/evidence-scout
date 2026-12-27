---
name: dependency-audit
description: Review resolved third-party dependencies on explicit request to assess their origins, known vulnerabilities and exposure in a specific consumer.
license: MIT
---

Use audit mode. Identify the candidate, installation boundary and consumers. A change with no third-party dependency surface is inapplicable. If dependencies are expected but resolution records are missing, report the coverage gap and request the authoritative lockfile or build inventory.

Deliver a **dependency audit report** in the response or requested report file.

1. Reconcile declarations with resolved instances, including nested versions and build or test dependencies. For each, record ecosystem, name, exact version, dependency path, purpose and source. Cite the lock, registry, revision or artifact digest supporting provenance. State which integrity or publisher checks have evidence and which remain open.
2. Identify the advisory source, snapshot date and lookup coverage. Match ecosystem, package identity and resolved version against each affected range using that ecosystem’s version rules. Record the advisory ID, disposition and fixed release if known. Preserve unavailable lookups separately from completed lookups with zero matches.
3. For each affected instance, trace the relevant feature through each consumer's runtime, build or deployment configuration. Record the required conditions, supporting observations, potential impact and unresolved conditions. A version match establishes an affected component. A claim about exploitability requires evidence of the input boundary, active path and prerequisites in that environment.
4. Prioritize a specific upgrade, replacement or interim mitigation by exposure and fix availability. Name the responsible owner, an acceptance check on the new resolution and a consumer regression check. Give deferred findings a review trigger. Keep changes and deployment decisions with their owners.
