# Invariant Scout

Proposed specification · v1 · Python

## Product question

Which checks consistently protect an operation, where can a caller bypass them,
and which conclusions became less certain after a change?

A maintainer runs discovery on a retained snapshot, reviews the examples and
exceptions, and commits selected rules. CI checks those rules against later
snapshots. Discovery never changes enforcement implicitly.

## Proposed CLI

```sh
code-scout invariant discover --snapshot A --scope src --format json
code-scout invariant check --snapshot A --rules invariants.json --format json
code-scout invariant diff --from A --to B --rules invariants.json --format json
```

Use existing workspace resolution and snapshot readers. Require explicit snapshot
IDs. Resolve scope as repository-relative directories. Reject traversal and
ambiguous identities. Default to human output with the same verdicts as JSON.
Discovery writes candidates to stdout. Maintainers copy reviewed rule objects
into a versioned rules file. Check and diff never learn rules from the target.

## Evidence boundary

Reuse scan manifests, retained bytes, source revision IDs, content hashes,
citation validation and snapshot comparison. Read the full manifest before
filtering. Record every in-scope Python file as analyzed, unavailable or
unparseable. Missing retained bytes must never trigger a live checkout fallback.
Reject corrupt bytes. If the manifest cannot establish the file universe,
mark coverage incomplete. Static ranking can prioritize inspection but cannot
define the population. Existing verify packs are suitable for explaining a
finding after analysis.

Add a Python AST extractor, a control-flow graph per function, a bounded helper
resolver and a rule evaluator. Keep derived facts outside the scan schema for
the prototype. Never import or execute the target project.

## First rule family

For every call to a resolved operation, a named Boolean predicate on the
same argument must have returned true on every modeled path reaching the call.
This describes a check performed before use. It does not establish that the
predicate implements the intended business policy.

Illustrative rules file:

```json
{
  "version": 1,
  "rules": [{
    "id": "publish-validated-record",
    "scope": ["src"],
    "sink": {"symbol": "store.publish", "argument": 0},
    "requires": [{"symbol": "checks.valid", "argument": 0}]
  }]
}
```

Symbols are repository module-qualified functions. Positions are zero-based
positional arguments. Multiple requirements are conjunctive. Reject duplicate
IDs, invalid positions and unsupported schema versions. Report unresolved
bindings and unsupported argument forms explicitly.

## Deterministic recursive analysis

1. Sort files by normalized path and sites by byte offset. Resolve local
   functions and explicit imports including aliases. Flag ambiguous matching
   calls for review. Dynamic dispatch limits the scope of any conclusion.
2. Extract direct predicate calls in if conditions, including negation and
   early returns. Track the argument by binding and assignment version.
   Intersect established facts at branch joins. Reassignment invalidates a
   fact for the new value. Treat possible mutation, unsupported exception
   flow and unsupported loops affecting the result as unknown.
3. Group calls by sink and argument position. Propose predicates established
   at two or more distinct enclosing functions and at least 80% of classified
   functions. Count each function once. Any witnessed bypass makes that
   function an exception, otherwise any unknown makes it unknown. Publish
   all three counts and the number of excluded files. These initial thresholds
   rank conventions only. Check accepted rules even below threshold.
4. For each candidate, revisit every matching site, including exceptions.
   Follow direct helper calls to determine whether every normal return
   establishes the predicate on the corresponding parameter. A helper that
   raises on failure qualifies. A helper returning an ignored Boolean does
   not establish the fact. Never infer a guard from a name alone.
5. Traverse helpers in source order. Default limits are four call edges and
   100 distinct helper expansions per site and predicate. Cycles and exhausted
   budgets yield unknown. Cache summaries by snapshot, function, argument
   mapping, predicate, analyzer version and remaining budget. Cache hits must
   charge the same logical work as cold evaluation. Never reuse cycle-dependent
   summaries outside their active call context.

The controller owns recursion, stopping and aggregation. The original RLM
lets a model program the decomposition. This design borrows recursive context
inspection and replaces model decisions with fixed operators. Optional model
suggestions enter as untrusted rule proposals requiring schema validation,
deterministic checking and human acceptance. No provider is required for v1.

## Evidence and verdicts

Emit one record per rule and site with rule ID, snapshot ID, qualified caller,
sink span, verdict, reason and ordered evidence references. Each reference
includes repository ID, source revision ID, content SHA-256, path and line
range. Attach the guard and helper chain for support, or branch choices and
the sink for a bypass. Revalidate references against retained bytes.

- **Supported** — all modeled paths establish the guard.
- **Bypass** — a concrete sequence of supported control-flow edges reaches
  the sink without the required check. Label this a static path. Runtime
  feasibility may depend on data relationships outside the analysis.
- **Unknown** — unresolved semantics prevent either conclusion. An absent
  search hit alone can never establish a bypass.

Rule summaries include site totals by verdict, file coverage, exclusions,
budget consumption and an explicit no-sites flag. Preserve known bypasses
when other sites are unknown. Never report a rule as satisfied with zero sites.
A clean result applies only to the declared scope and supported call forms.

## Replay and change verification

Canonical JSON uses sorted keys, stable arrays, UTF-8 and no timestamps,
absolute host paths or timings. Include schema version, analyzer and Python
versions, snapshot identity, normalized rules digest, scope and budgets.
Identical inputs must produce byte-identical JSON.

Match sites across snapshots by rule ID, module, qualified caller and
normalized sink expression excluding locations. Ambiguous duplicates are
unmatched. Show added and removed sites, supported-to-bypass transitions,
new unknowns and lost file coverage. A removed site alone cannot establish
a fix. Evaluate both snapshots with identical rules and analyzer settings.

Discovery exits 0 on a completed report. Check and diff exit 1 for any
target bypass, 2 for invalid inputs or integrity failure, 3 for incomplete
coverage, unknowns or no sites, otherwise 0. Priority is 2, 1, 3, 0.
Diff reports baseline uncertainty separately. CI enforcement is opt-in
through an explicitly supplied rules file.

## Acceptance criteria

- Plant four independently guarded functions and one unguarded function.
  Discover the 4/5 convention and cite the fifth path. Duplicating calls
  within one function must not change the ratio.
- Exercise early return, raising helper, ignored Boolean, reassignment,
  import alias, guard on a different object and a branch that skips validation.
  Check the expected verdict and cited lines for each.
- Force recursion, budget exhaustion, missing bytes and syntax errors.
  Require explicit uncertainty. Tampered retained content must fail integrity.
- Change live files after scanning. Replay the old snapshot offline with
  shuffled traversal inputs and warm and cold caches. Compare JSON bytes.
- Compare A and B after deleting one guard, shifting unrelated lines and
  making another file unavailable. Report the bypass and coverage loss together.
- Evaluate Evidence Scout's documented historical citation identity requirement
  as a feasibility study. Trace where verified status originates and whether
  repository ID, revision ID and hash are checked. Record unsupported forms
  if status construction requires a separate return-value rule family.
  Keep the documented requirement out of discovery inputs.

## Delivery order

1. Implement snapshot enumeration, coverage accounting and explicit rule checks
   against fixtures. Require reproducible evidence before adding inference.
2. Add candidate mining and inspect the first ten candidates on Evidence Scout.
   Record maintainer acceptance, false positives, unknown rate and analysis cost.
3. Add snapshot diff and opt-in gates. Evaluate optional RLM suggestions against
   the same baseline by counting additional accepted, reproducible rules.

## Design references

- [Evidence Scout retained evidence and verification](../README.md)
- [Engler et al., Bugs as Deviant Behavior](https://web.stanford.edu/~engler/deviant-sosp-01.pdf)
- [Daikon dynamic invariant detection](https://plse.cs.washington.edu/daikon/)
- [Zhang et al., Recursive Language Models](https://arxiv.org/abs/2512.24601)

## Historical citation feasibility

In [citations.py](../src/code_scout/engines/citations.py#L276), the query selects
the cited source revision ID. Lines 294–311 compare repository ID, relative
path and content SHA-256 and recompute SHA-256 over retained bytes. Failure
returns no bytes with a warning. At lines 331–344 an unbound source yields
unknown. Bound bytes permit historical verified even with missing live source.
Live comparison determines freshness separately.

This requires tracking tuple returns, SQL row provenance, digest equality,
optional bytes across functions and the first positional literal of a returned
SourceAssessment constructor. A Boolean guard on a sink argument cannot express
that relationship. Discovery received only the snapshot and directory scope.

## Offline measurement, 27 December 2026

**Incomplete** at 90.007 seconds in discovery, including setup and process
cleanup. Init and default scan completed on a disposable copy of
`src/code_scout`. Discovery used that directory alone and the scan snapshot.
The shared 90-second deadline expired before a report arrived. Candidate
count, coverage, unknown rate, logical cost, false positives and precision
are unknown. All candidate reviews and maintainer acceptance remain pending.

From the wheel project root run the measurement or the small planted
4/5 example (which passes the discovered rule to check and diff) separately.

```sh
.venv/bin/python scripts/measure_invariant.py
.venv/bin/python -m pytest -q tests/code_scout/invariants/test_invariant_evaluation.py
```
