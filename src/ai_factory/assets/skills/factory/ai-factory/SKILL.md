---
name: ai-factory
description: Use for AI Factory workspace setup, equipping a Command Center with skills and agents, or checking Factory workflow status and the next action.
---

# Operate AI Factory

Confirm the repository checkout, intended Command Center path and requested action. Resolve paths from the working directory. Check `factory --help` and the selected subcommand's `--help` against docs/ai_factory/README.md in Evidence Scout. If the executable is missing, use `uv run --locked factory` from that project with absolute workspace paths.

For an existing center run `factory status --workspace CENTER --json`. Report ownership, drift and pending runs. For incomplete setup run `factory doctor --workspace CENTER --offline --json` and report blocking diagnostics. Resume interrupted publication only with the original plan and approval using the matching init or equip recover command. Preserve existing files.

- **Status** ends with the observed state and next action. Keep inspection read-only. For source tracing use `code-scout-cli`. For story acceptance checks invoke `factory-verify` from the engineering pack.
- **Setup** requires a parent workspace and checkout. Run `factory assess --workspace PARENT --repo CHECKOUT --json`. Review the assessment, repository mapping and option selection with `factory design plan`. With a completed design run `factory init plan --workspace PARENT --assessment assessment.json --mapping mapping.json --design reviewed.json --destination center --json` substituting the requested destination. Report missing inputs or planned files.
- **Equip** requires an initialized center and selected profile. If setup is absent, report the setup inputs above and stop. Run `factory equip plan --workspace CENTER --profile site-ts --json` for the site-ts profile. Report selected skills, agents, prerequisites and proposed writes. End previews here.

Keep plans read-only. Publish only on an explicit installation request with the reviewed plan and matching approval. Run `factory init apply --plan plan.json --approval approval.json --json` or `factory equip apply --workspace CENTER --plan plan.json --approval approval.json --json` using the supplied files. Limit writes to approved targets and Factory journals. Check the result diagnostics and rerun status to confirm managed files and installation. Report any pending recovery or drift before claiming success.
