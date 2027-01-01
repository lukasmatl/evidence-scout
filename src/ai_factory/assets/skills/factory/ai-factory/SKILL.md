---
name: ai-factory
description: Use for AI Factory workspace setup, equipping a Command Center with skills and agents, or checking Factory workflow status and the next action.
---

# Operate AI Factory

Confirm the repository checkout, intended Command Center path and requested action. Resolve paths from the working directory. Check `factory --help` and the selected subcommand's `--help` against docs/ai_factory/README.md in Evidence Scout. If the executable is missing, use `uv run --locked factory` from that project with absolute workspace paths.

For an existing center run `factory status --workspace CENTER --json`. Report ownership, drift and pending runs. For incomplete setup run `factory doctor --workspace CENTER --offline --json` and report blocking diagnostics. Resume interrupted publication only with the original plan and approval using the matching init or equip recover command. Preserve existing files.

- **Status** ends with the observed state and next action. Keep inspection read-only. For source tracing use `code-scout-cli`. For story acceptance checks invoke `factory-verify` from the engineering pack.
- **Setup** before proposing a layout run `code-scout repos list --workspace PATH --format json` with the absolute workspace. Include PATH itself when it is a checkout (.git file or directory), even if only children appear. Resolve ambiguous entries with `code-scout repos show SELECTOR --workspace PATH --format json` using each returned selector. Deduplicate absolute checkout roots.
  - Start at the enclosing checkout root when inside a Git repository unless the user selected another workspace. Compare the recommendation from `factory setup --all --dry-run --json --workspace PATH` with the scan. For a root checkout with nested repositories default to the root and ask whether to include nested repositories. For one checkout under a non-Git folder recommend that checkout as ROOT. For incomplete scans review diagnostics before selecting scope.
  - For a standalone checkout or monorepo recommend one in-repo center because all packages share a checkout. No sibling is required.
  - For multiple checkouts under a non-Git folder recommend a shared workspace center at PATH for coordinated work. List repositories for selection and offer any single checkout as its own root.
  - If Code Scout is unavailable, explain the missing executable. If discovery failed, report the error. If discovery is empty after checking PATH, explain that no checkout was found. Offer manual root selection in each case.
  - Show detected roots, recommended scope, reason and absolute ROOT/.evidence-scout/factory/ destination. Write nothing. Wait for the user to accept or adjust scope before preview.
  - Set ROOT to the chosen absolute root. Run `factory assess --workspace ROOT --repo CHECKOUT --json` repeating --repo for selected repositories only. Review mapping and options with `factory design plan`. With matching reviewed inputs run `factory init plan --workspace ROOT --assessment assessment.json --mapping mapping.json --design reviewed.json --destination .evidence-scout/factory --json`. Report missing inputs or planned files. Require separate publication approval.
- **Equip** requires an initialized center and selected profile. If setup is absent, report the setup inputs above and stop. Run `factory equip plan --workspace CENTER --profile site-ts --json` for the site-ts profile. Report selected skills, agents, prerequisites and proposed writes. End previews here.

Keep plans read-only. Publish only on an explicit installation request with the reviewed plan and matching approval. Run `factory init apply --plan plan.json --approval approval.json --json` or `factory equip apply --workspace CENTER --plan plan.json --approval approval.json --json` using the supplied files. Limit writes to approved targets and Factory journals. Check the result diagnostics and rerun status to confirm managed files and installation. Report any pending recovery or drift before claiming success.
