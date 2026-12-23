---
name: factory-tickets
description: Export a reviewed specification into dependency-ordered Ralph stories and a separate criterion map when the operator requests ticket planning.
license: MIT
---

In planning mode write a fresh local planning packet. In advisory mode present candidate slices in chat. Stop if spec review has unresolved decisions or incomplete evidence plans. Pending observations can proceed when their approved success rules and review plans are complete.

Start with the approved specification and criterion revision histories. For each story describe one actor in context, the public action, its observable result and why it matters. Walk a concrete example through that entry point. Split work that needs two independent demonstrations. Name a dependency only when the earlier story supplies behavior the later example needs. Review each slice and dependency with the owner.

Use the [Factory skill helpers](../../../references/skill-helpers.md) with the pinned Node runtime. If the helper or a compatible Ralph JSON tracker is unavailable, return the draft and identify the missing export prerequisite. Check the installed tracker version and native fields. Never launch Ralph or publish tracker changes here.

Supply a JSON plan containing spec (ordered revision paths), criteria (one ordered path list per criterion) and stories in priority order. Resolve paths relative to the plan. Each story has id, title, description, criteria (IDs) and dependsOn (IDs, including an explicit empty array for roots). Run node packages/core/dist/skill-tools.js export-tickets PLAN and review the preview. Require full criterion coverage and reject invalid graphs before export. Preserve the approved gate, scope, manual review and evidence requirements in the external map.

Obtain an explicit operator decision covering the preview digest. Record actor, decision ("approve") and digest in an approval JSON file. Run the same command with --approval FILE --output NEW_DIRECTORY for the reviewed pair. Hand off prd.json and criterion-map.json together. Completion flags belong to Ralph after launch.
