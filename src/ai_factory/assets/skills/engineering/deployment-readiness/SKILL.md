---
name: deployment-readiness
description: Review deployment readiness.
---

Review existing local records only. For each item record pass, fail or unknown with path, job or log selector and candidate revision.
- Trace workflow triggers and target environment to protected approval gates. Flag empty jobs and missing owners.
- Match build and test results to the artifact digest and revision. A declared job alone leaves execution unknown.
- Check configuration names, migration compatibility and backup restore evidence without copying secrets.
- Identify the previous artifact, rollback steps, rehearsal result and operator. Check smoke probes, alert thresholds and abort conditions.
Report blocked for failures and incomplete for missing evidence. List the evidence needed to clear each gap. Leave approval and deployment to the release owner.
