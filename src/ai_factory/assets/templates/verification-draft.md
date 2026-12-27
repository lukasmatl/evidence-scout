Check ID: `{check_id}`
Working directory: logical checkout `{repo}` in a disposable copy
Invocation: `npm run test`
Prerequisites: Owner approval of the command, lifecycle hooks and target assertion. Use the
repository's supported Node and npm versions and provision dependencies from package-lock.json.
Timeout: 300 seconds (draft budget for owner review)
Expected observations: Identify the approved failing assertion on the broken candidate and its
passing result after the fix. Record the relevant suite result and exact candidate revisions.
Cleanup: Stop processes started by the check and discard the disposable copy after recording
the reviewed summary.