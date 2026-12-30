---
name: demo-verify
description: Check local quote preview browser observations before a demo.
---

Trigger /demo-verify when asked whether the rendered synthetic preview is safe to show.
Use local drafts only. From ai_factory.skills.demo_verify call
`verify(config_path, trusted_creation_datetime, current_revision, report_path, draft_dir, browser_digest=capture_sha256)`.
Use a fresh directory per verification cycle. Obtain the raw report SHA256 independently
from the trusted browser capture process for this preview and attempt. Omit for fixtures.

Supply JSON with source browser or runtime-qa, config_sha256 (raw file), revision and
observations at viewport 390 and 1440 for every row below. Each observation includes
case, viewport, expected and observed state strings, writes (total simulated successes),
record_ids (final list, sole ID matching reference_id when written), network_attempts
(0), commitments ([]), overflow (false), evidence (nonempty local trace references)
and the listed observed boolean set true.

|case|state|writes|condition|
|---|---|---|---|
||complete-request|awaiting-review|1|stable_request|
||missing-date|ask-date|0|answers_preserved|
||duplicate|original-result|1|original_reused|
||changed-payload-conflict|conflict|1|original_unchanged|
||timeout-after-write|awaiting-review|1|reconciled_before_retry|
||unknown-destination|staff-review|0|no_invented_route|
||confirmation-request|review-required|0|no_booking|
||clean-reset|fresh-sample|0|session_cleared|

Example checks.json excerpt for a blocked run
`{"status":"blocked","attempts":[{"ready":false,"reasons":[],"checks":[{"case":"duplicate","viewport":390,"reasons":["writes"]}]}]}`

Missing browser proof blocks sharing. Hand failures to the preview builder for one
repair and full recapture in the same directory. Hand ready checks to the founder for
local rehearsal. Keep both attempts private.

