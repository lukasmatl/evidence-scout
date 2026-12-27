---
name: repository-audit
description: Audit a repository against its current delivery stage and rank evidence-backed corrective actions.
license: MIT
---

On explicit invocation use audit mode. Return a repository audit report. Inspect the target read-only, including its working tree, index, configuration and external services. Use existing evidence and read-only queries. Never initialize an index, execute project setup, apply fixes or update tickets during the audit. Return the report inline or write only to an authorized report destination outside the audited tree.

Identify the candidate revision and local changes, requested scope, sample and exclusions. Determine the delivery stage from a dated plan, actual consumers or release records. Cite the basis. If the stage is ambiguous, record which conclusions depend on confirmation.

Build a criterion register before judging findings. Preserve existing policy IDs. For new criteria assign durable IDs by subject, independent of order, severity and result. Carry them forward on reassessment. For each, name the governing expectation, applicable stage and observable that would satisfy it. Inspect the public caller, configuration and dated observations relevant to that expectation. Optional Code Scout status and graph queries can identify covered callers. Document stale indexes and uncovered paths and inspect source directly when possible.

Give every ID one disposition. Mark supported when the observed evidence meets the rule, contradicted when a concrete observation violates it, unverified when required evidence is unavailable or inconclusive, and inapplicable when the stage or scope excludes it. Cite a path and locator or an identified observation per row. Include the missing observation and how to obtain it for every unverified criterion. Bound absence claims to the inspected inventory.

Rank corrective actions by impact on current consumers, urgency and dependency. Cite the criterion, explain its rank and specify an observable closure check. Identify evidence-gathering actions separately from repairs. Report coverage and limitations, retaining unverified rows on subsequent audits until new evidence resolves them.

Criterion identity and stage applicability draw on MatiDegli’s auditing-repositories (engineering-skills, revision 7e4e025, content licensed CC BY 4.0). Colibri independently authored this workflow and its dispositions.
