---
name: runtime-qa
description: Exercise a running application through its user interface and report whether the observed outcome agrees with network, console and persisted state.
license: MIT
---

Use audit mode on explicit invocation. Agree on the target build, user journey, expected outcome and permitted test effects. Write only the report and its supporting evidence. Product fixes require a separate task.

Start the approved build in a disposable environment. Use a fresh browser profile, synthetic records and isolated backing services. Redirect external effects to local sinks. If the boundary cannot be established, mark the affected journey blocked. Choose a durable evidence directory outside disposable state before launching.

Record the build, browser, viewport and starting records. Attach request, response, browser console and uncaught error observers before navigation. Drive the real controls as the user would. Capture the resulting visible status and inspect the affected record or delivery sink independently. Reload or reopen when persistence matters. Compare the expected state change with the observed count and contents. Include a relevant failure or recovery path. Record unavailable channels as unobserved.

Write a runtime QA report identifying each action, expectation, observed user outcome, relevant request/status, console diagnostic and actual side effect. Mark each journey passed, failed or blocked, explain mismatches and link retained evidence. A screenshot supports only the visible state. Exclude credentials and identifying records from every capture.

Close the test session, stop only services started for the run and dispose of transient records and profiles. Reopen retained evidence after cleanup, record cleanup status and state which platforms or paths remain untested.
