# Command Center option catalog v1

Each row is independently selectable per repository. Include generates local guidance or configuration under the listed area. Reuse records a reference to an existing scoped source without copying or modifying it. Leave out generates no module. Revisit also generates no module and records the condition for reconsideration. Omitted options default to off. All references must resolve within approved scope.

| ID | When valuable | Output or cost |
|---|---|---|
| quickstart | Setup spans several commands or services | FACTORY.md setup and cleanup section |
| architecture | Several packages or unclear boundaries | knowledge/ component map, refresh on structural changes |
| domain | Recurring business terms and invariants | knowledge/ glossary, needs owner review |
| decisions | ADRs or consequential tradeoffs | knowledge/ decision index, prefer existing ADRs |
| conventions | Framework or team-specific practices | knowledge/ coding guide |
| dependencies | Shared packages or coupled repositories | knowledge/ dependency map, requires evidence for each edge |
| agent-guide | Agent needs project-specific navigation | FACTORY.md agent section |
| skills | Repeated workflows warrant reusable instructions | Reviewed skill selection for equip preview, needs host and rights checks |
| roles | Distinct author and reviewer responsibilities | Worker role proposals, no permissions granted |
| tasks | Work needs structured handoffs | backlog/tasks.json draft items |
| criteria | Outcomes are underspecified | Acceptance examples in verification/ |
| unit | Pure logic or existing unit suite | verification/ unit runbook |
| integration | Multiple services or persistence | verification/ fixture and cleanup guide |
| api | Public endpoints or schemas | verification/ contract guide |
| browser | User-visible interactions | verification/ browser guide, needs supported browser |
| accessibility | Keyboard or assistive interaction | verification/ accessibility scenarios |
| mobile | Responsive layouts or mobile clients | verification/ device matrix, needs target selection |
| properties | Invariants across many inputs | verification/ property examples, needs an oracle |
| handoff | Reviewer needs reproducible results | evidence/ sanitized handoff template |
| ci | Existing CI or requested merge policy | governance/ CI mapping, no CI edits |
| provenance | Multiple authors or audit requirements | evidence/ attribution fields, exclude raw sessions |
| maintenance | Frequent tool or skill changes | governance/ review schedule guidance |
| remote | Repeated blocked work awaiting capacity | Phase 3 proposal only, requires qualified isolation |
| search | Repeated misses finding prior decisions | Later benchmark proposal only, requires labeled queries |

## Starting points

- **Lean** starts with quickstart and agent-guide.
- **Feature delivery** adds tasks, criteria, handoff and the most relevant existing check to Lean.
- **Review** starts with criteria, handoff and ci for an established workflow.
- **Custom** starts empty.

Presets seed suggestions only. Prefer reuse when a maintained source exists. A browser dependency alone is weak evidence. If a browser suite is requested but prerequisites are unclear, defer activation and propose a manual scenario. A service with existing API assertions can reuse them without adding a browser or a new test engine.

## Draft selection example

Illustrative paths only. Replace with observed evidence. The owner can choose different presets per repository.

```json
{
  "version": 1,
  "repositories": [
    {
      "id": "web",
      "preset": "custom",
      "include": ["agent-guide", "handoff"],
      "reuse": {"quickstart": "README.md#development"},
      "exclude": ["remote", "search"],
      "defer": {"browser": "Revisit when the owner selects a supported browser"},
      "settings": {"agent": "codex", "detail": "brief"}
    }
  ]
}
```

Use one row per selected logical repository. IDs must be unique across the four choice groups within each row. Settings describe the target host and guide depth (brief or detailed). Leave unknown settings unset. Explicit exclusions persist across reassessment. Never put credentials, absolute paths or executable commands into the selection.
