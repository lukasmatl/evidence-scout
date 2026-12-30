---
name: release-evidence
description: Map agreed acceptance cases to local factory-verify results for draft handover.
---

Trigger only on /release-evidence. Use supplied sanitized local drafts only.
Read agreed cases with expected outcomes and task IDs, target revision and
environment, factory-verify exports, unresolved risks, operating notes and
rollback instructions. List optional Code Scout or Review Scout references
as context only. Never fetch links, execute artifacts or include secrets.

Write only draft evidence.md in the supplied local draft directory.
Start BLOCKED. Render every agreed case even when untested. Require unique
case IDs and exactly one result per case, matching task, exact revision and
environment, explicit PASS, actual matching expected and a present local
artifact. Reject unknown cases, duplicate or conflicting records, failed or
skipped checks and missing fields or sections. Require explicit risks (none
if confirmed). Mark CLEAN only when every check holds and coverage is nonempty.
Show mismatches verbatim after sanitizing, label missing values unknown and
request a fresh factory-verify run for affected tasks.

Example input
```json
{"revision":"abc1234","environment":"stage","cases":[["A","T1","saved"],["B","T2","rejected"]],"results":[["A","T1","abc1234","stage","PASS","saved","a.log"],["B","T2","abc1234","stage","PASS","rejected","b.log"]]}
```

Output example with supplied operator notes

# Draft evidence — CLEAN
Target abc1234 / stage

Case | Task | Revision | Environment | factory-verify | Expected | Actual | Artifact
--- | --- | --- | --- | --- | --- | --- | ---
A | T1 | abc1234 | stage | PASS | saved | saved | a.log
B | T2 | abc1234 | stage | PASS | rejected | rejected | b.log

Unresolved risks — none reported
Operating notes — check the import queue after each batch.
Rollback — pause imports, restore the previous snapshot and verify row counts.

Blocked example replacing B's result (retain A and all sections)
```json
["B","T2","abc1234","stage","SKIP","unknown","b.log"]
```
# Draft evidence — BLOCKED
B | T2 | abc1234 | stage | SKIP | rejected | unknown | b.log

Handoff to the founder for review and operator follow-up. Deployment
approval is separate. Never deploy or publish.
