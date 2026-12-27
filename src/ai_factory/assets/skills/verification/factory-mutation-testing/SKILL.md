---
name: factory-mutation-testing
description: Measure which injected fixture defects a fixed set of checks detects and explain any surviving or excluded variants.
license: MIT
---

On explicit invocation use audit mode and deliver a mutation-testing report. Select a synthetic fixture with a stated input domain and observable contract. Use a fresh disposable copy per variant. Never mutate live production data. If a fixture or its checks can reach a live service, stop until an isolated substitute is available.

Freeze the baseline bytes, check inputs, commands and expected results. Run the unchanged checks on the baseline first. Resolve a failing baseline before measuring detection. Apply one identified change per copy. Check that the edit landed, then run the same checks with the same environment and limits. Retain the candidate identity, exit status, failing assertion and observed value. Investigate unrelated runner failures before assigning an outcome.

- Killed: a runnable mutant triggers a contract check that passed on the baseline.
- Survived: checks pass despite a behavioral difference. Record a distinguishing input and the missing assertion. Keep proposed checks outside the measured suite.
- Invalid: the mutation cannot produce a meaningful executable fixture. Record the setup or validation diagnostic.
- Equivalent: demonstrate identical observable behavior for the entire stated domain by proof or exhaustive comparison. Passing sampled checks alone leaves equivalence unresolved.

Report counts and compute killed / (killed + survived) for classified, valid, non-equivalent mutants. With an empty denominator report the score as undefined. List unresolved or interrupted runs separately and qualify any partial score. Include replay instructions, isolation scope and limits of the conclusion. Only the report is a durable audit write.
