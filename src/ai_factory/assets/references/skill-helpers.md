# Factory skill helpers

Run these commands from the Factory root or use an absolute path to the
compiled entry point. Build the Factory first if using a source workspace.
Use absolute paths for input and output files outside your current directory.

```sh
node packages/core/dist/skill-tools.js require-code-scout OPERATION
node packages/core/dist/skill-tools.js validate-artifact REVISION_JSON [REVISION_JSON ...]
node packages/core/dist/skill-tools.js export-tickets PLAN_JSON
node packages/core/dist/skill-tools.js export-tickets PLAN_JSON --approval APPROVAL_JSON --output NEW_DIRECTORY
node packages/core/dist/skill-tools.js assess-verification --workspace WORK --story STORY --packet EXPORT_DIR --map-digest APPROVED_MAP_SHA256 --capture CAPTURE_JSON
node packages/core/dist/skill-tools.js assess-verification --workspace WORK --story STORY --packet EXPORT_DIR --map-digest APPROVED_MAP_SHA256 --provider local
```

Pass artifact revisions oldest first with their Markdown counterparts beside
them. The [artifact schema](../schemas/artifact-v1.schema.json) defines the
record format. Acceptance artifacts also require the related input histories.
Append a separate `--related-history REVISION_JSON [REVISION_JSON ...]` for
each such history.

Assessment reads native Scout evidence using `code-scout change evidence`
and `code-scout change show` in capture mode. Select this mode explicitly with
`--provider code-scout` or use the existing `--capture` invocation.
Use the admitted Scout installation on PATH. Before managed admission,
begin/resume, verification, or finish, run the prerequisite helper with the
operation name, or `factory scout require --operation OPERATION --json`.
A missing or non-executable Scout produces a nonzero exit and
`CODE_SCOUT_REQUIRED` with installation guidance. The helper emits the
diagnostic on stderr without assessment JSON. The CLI uses its diagnostic
envelope. A successful preflight establishes executable availability only.
Admission, approvals, and native evidence checks still apply.
The supported policy format has bare profile names and
`[[profiles.PROFILE.steps]]` tables. Gate binding fields use string, boolean,
and string-array values. Gate arguments are compared with
retained evidence. Use `--review FILE --review-digest SHA256` for approved
review observations. Keep the approved digest independent of the file.

Select local mode explicitly with `--provider local` for approved file
inspection criteria. It performs fresh TypeScript observations and binds
them to the approved criterion map and scoped workspace revision. Each
eligible criterion must have evidence type `inspection`, no gate, and
review requirement `Verify local file evidence`. Its success rule is a JSON
object such as `{"kind":"file-exists","path":"labels/value"}` or
`{"kind":"file-sha256","path":"labels/value","sha256":"EXPECTED_SHA256"}`
(substitute the actual lowercase SHA-256 digest). Paths are workspace-relative
and files must be regular, singly linked, and at most 16 MiB.

For a local-only packet, local mode requires neither Scout nor a capture file. Capture and review
options are incompatible with it. All criteria must be supported for exit
zero. Native gates, provider-specific evidence and human reviews remain
blocking. Mixed packets check the Scout prerequisite before observing local files
even when local mode is explicitly selected. Acceptance requires capture-based assessment and any
applicable approved reviews. Both modes return the assessment JSON report;
retain blocked reports and their evidence. Failed assessments never trigger
another provider. Preserve the existing admission, policy, approval and release
decisions wherever those are required.

The [LStack release notices](lstack-third-party-notices.md), [ticket helper
license](../skills/engineering/factory-tickets/LICENSE.txt),
[assessment license](../skills/engineering/factory-verify/LICENSE.txt), and
[schema license](../schemas/license.txt) accompany these ports.
