---
name: factory-formal-verification
description: Audit a high-risk invariant on explicit request using a source-bound model or a mechanically checked proof.
license: MIT
---

Use audit mode. Identify the owner, consequence of failure, invariant and decision the result could change. If ordinary examples adequately cover the risk, report inapplicable and explain why. Use finite model checking when event order or reachable states matter. Use a proof for a quantified property with precise semantics and reviewable premises. Record missing source, authority or checker as blocked.

Map each modeled action, initial state and atomic boundary to a symbol in the identified candidate. Record source and model digests, environment assumptions, excluded behavior, finite domains and exploration limits. For a proof, bind the theorem and definitions to the same source and inventory axioms and unfinished obligations. Explain how abstraction could hide a failure.

Rehearse the same checker against the candidate and a disposable plausible mutant. Keep the violated invariant, ordered witness and states, or failed proof obligation. Distinguish tool errors, exhaustion and incomplete search from evidence of a violation. If the mutant survives, revisit the property or mapping.

Deliver a report with commands, identities, bounds, observations and residual risk. For an owner-approved checker, record the exact standalone gate command, scope, tool version and expected exit semantics. Require successful completion over the approved domain. Reassess applicability after source, model or policy drift. Activating a live gate requires its owner's decision. Limit every conclusion to the checked model or theorem and its premises.
