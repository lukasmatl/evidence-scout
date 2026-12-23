---
name: factory-security
description: Review an authorized local candidate for security risks in trust boundaries, dependency selection and effective configuration.
license: MIT
---

On explicit invocation use audit mode. Deliver a security report. Establish the authorized candidate, environment, paths and permitted observations. Keep the candidate read-only. Where authorization is unclear, record the missing scope and ask before probing.

Trace each relevant principal and input to the protected resource and the component enforcing policy. Check effective settings, including missing values and overrides. Compare requested dependencies with resolved versions, origins and integrity evidence. Check whether a suspected dependency actually reaches the reviewed consumer. Record missing deployment or advisory evidence separately.

Confirm concerns by reading the controlling source or evaluating inert synthetic inputs with a trusted local parser or existing benign check. Avoid executing untrusted dependencies, accessing secrets, contacting external services or attempting exploitation. If safe evidence is insufficient, leave the finding open. Check neighboring consumers for the same control and retain evidence that clears a suspected case.

Identify the candidate revision or digest and record the expected control, observed value, affected principal, evidence location, plausible consequence and priority for each finding. Distinguish confirmed behavior, cleared suspicions and unresolved exposure. Recommend a specific repair and a safe check that would establish its effect on the revised candidate. Limit writes to the requested report and redact sensitive evidence.
