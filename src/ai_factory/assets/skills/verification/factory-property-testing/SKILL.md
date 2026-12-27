---
name: factory-property-testing
description: Audit a candidate with seeded property tests when a domain contract should hold across generated inputs and failures need replayable counterexamples.
license: MIT
---

On explicit invocation use audit mode. Deliver a property-testing report. Identify the candidate and public interface. Derive each property from an independent domain rule before reading the implementation for invocation details. State the valid domain, the observable relation or oracle, and the required behavior for invalid inputs. Flag unresolved rules.

Choose generators that reach the meaningful partitions, including exact boundaries. Pin rare cases alongside generated cases. Record the generator, runtime, seed, case budget and executed counts so the same stream can be replayed. Check that the oracle can fail and that generated cases reach the assertion.

Exercise the actual candidate in isolation through its public interface. Capture expected and observed behavior, including the rejection contract. A setup exception or a discarded case supplies no observation of the property.

For each distinct failure retain the original input. Reduce it with smaller domain-preserving candidates, rerunning the same assertion against the same implementation. Keep reductions only while they reproduce the same discrepancy. Record the final witness, shrink rule and stopping condition, and replay the witness directly. Report passing coverage, failures and gaps separately. Include candidate and harness identities and replay commands. Keep durable writes to the report unless the operator authorizes additional artifacts.

## Numerical correctness review

Replay trusted worked examples from the approved specification or an independent
reference. Record the source, inputs, expected and actual results. Check input
and output units and verify conversions by hand. Exercise zero, both domain
limits and values immediately inside and outside each limit against the specified
error behavior. Check positive and negative halfway cases and their neighbors
for the required rounding mode, precision and rounding stage. Compare exact
outputs exactly. For approximate results document approved absolute and relative
tolerances and require |actual − expected| ≤ max(abs_tol, rel_tol × |expected|).
Use the absolute bound near zero. Report discrepancies and mark missing reference
values or tolerance rules as unresolved.
