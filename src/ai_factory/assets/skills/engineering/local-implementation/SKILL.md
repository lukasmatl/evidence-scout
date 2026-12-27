---
name: local-implementation
description: Implement an approved local change.
---

1. Confirm explicit owner approval, editable paths, acceptance examples and allowed checks. Stop for missing scope or a managed assignment requiring runner admission. CI grants no authority.
2. Trace the relevant workflow job to its entry point and tests. Record existing changes and reproduce the failing example using an approved offline check if available.
3. Add a focused regression case and edit only the smallest affected path. Preserve unrelated edits. Stop for approval before expanding scope or changing release settings.
4. Repeat the check and inspect the diff against each criterion. Return paths, outcomes and unverified criteria. Report unavailable tools as blockers. Leave commit and release to the owner.
