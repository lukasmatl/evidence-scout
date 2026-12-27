# Factory guide

## Setup

Resolve each logical repository through workspace.json from the workspace parent.
Read the cited repository instructions in knowledge/README.md. Confirm the runtime,
lockfile and dependency setup with the owner before installing anything.

## Start

Use the repository's documented launch procedure after the owner confirms the
command, prerequisites, ports and service dependencies. See the declared launch
signals in the knowledge guide.

## Test

Choose the owner-approved check and expected observation. Review the cited scripts
and their lifecycle hooks before running them. Record the exact invocation and
candidate revision, the observed result and any coverage gaps.

## Cleanup

Stop services started for the check. Remove only disposable artifacts created
for that run. Preserve existing files and owner changes.

## Escalation

Stop and tell the owner when scope changes, prerequisites are missing or a check
cannot be interpreted. Include the affected repository, evidence and blocker.

## Handoff

Share the criterion ID, base and candidate revisions, check command, failing and
passing observations, suite result, artifact references, repair count and gaps.
Keep credentials, absolute bindings and raw logs private. Execution is disabled
in this preview.
