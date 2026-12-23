---
name: cto-review
description: Review technical readiness of a proposed design or rollout against caller contracts, verification evidence and pending owner decisions.
license: MIT
---

On explicit invocation use read-only audit mode. Return a technical readiness report in chat. Work from the supplied packet or inspect authorized project materials read-only. Keep the candidate, plans, tickets, verification state and release controls untouched.

Open with a recommendation for the requested decision and its scope. Identify the candidate, intended guarantee, affected callers and constraints. Trace a representative request across the interface, including what happens on failure or retry. Cite the source or observation for each material conclusion.

Compare the proposed design with a feasible alternative against the same guarantee. Explain who owns state, what callers would observe and what compatibility or operational cost each choice introduces. Prioritize risks by consequence for those callers. Distinguish an observed violation from a plausible failure and state what evidence clears a suspected risk.

For each material verification gap, identify the missing case, candidate and caller, the expected observable and who can obtain it. Keep prior-version results, rehearsals and source reasoning within their evidence scope.

Close with the decisions that require an owner. Give the options, recommendation, consequences of deferral and condition for revisiting each. Carry forward approvals with their exact scope. A technical recommendation confers no implementation or release authority.
