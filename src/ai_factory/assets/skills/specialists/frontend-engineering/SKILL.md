---
name: frontend-engineering
description: Review a responsive interface or component on explicit request. Trace public inputs and events through real callers and compare rendered states with the project's visual conventions.
license: MIT
---

Use audit mode. Deliver a **frontend engineering report** as the only write. Identify the candidate, changed surface and consuming task. If the change affects neither a rendered surface nor a component contract, give the reason and stop. If a relevant caller or rendering environment is unavailable, identify the observation still needed.

Read the public component signature alongside a consumer. Record required inputs, who owns state, supported variants, event payloads and what the caller does with them. Where TypeScript is used, inspect narrowing at the data boundary and check the project's types. Exercise the same control on distinguishable items or states and observe the resulting caller effect. Cover loading, error, empty and disabled states where the contract admits them.

Find a comparable shipped component or the project's approved tokens and layout rules. Compare hierarchy, typography, spacing and interaction states against that reference. Render representative content on both sides of relevant layout boundaries. Inspect wrapping, overflow, order and control reachability. Follow the task with supported input methods and observe focus and recovery when the state changes.

In the report, give each finding a caller, input or viewport, expected result, observed result and evidence. Keep visual observations separate from callback and state-transition evidence. Recommend the smallest local correction and a replay that distinguishes it from the defect. Refer shared token or primitive changes to the design-system owner when the evidence indicates a system-wide issue.
