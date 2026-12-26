# Evidence workflow skill boundary

## Supported Skill Entrypoints

- `code-scout-cli` routes non-trivial repository exploration through static discovery.
  `fast` handles unresolved localization and cross-file tracing. `verify` handles bounded claims.
- `code-scout-preflight` assesses task readiness and constraints.
- `code-scout-evaluate-evidence` evaluates a supplied evidence bundle and consumes
  a Code Scout result. In this workflow, a sufficient verification receipt is such a result.
- `code-scout-recommend-collection` identifies missing evidence and recommends collection.
- `code-scout-evidence-question-docs` documents behavioral claims with source evidence.
- `code-scout-codebase-health-audit` assesses codebase health using source inspection.

The specialized skills own their evidence classifications. For receipt inspection,
use read-only `change show`, `change session show`, or `change evidence` operations.
No model result can override a deterministic gate outcome.

Code Scout still does not add dedicated readiness CLI commands. The skills use the
existing public CLI and source evidence, with native verification retaining gate
execution and finish authority.
