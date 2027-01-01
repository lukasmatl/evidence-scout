---
name: ai-factory
description: Use for AI Factory workspace setup, equipping a Command Center with skills and agents, or checking Factory workflow status and the next action.
---

# Operate AI Factory

For Code Scout alone, check workspace status, run `code-scout init --workspace PATH` if configuration is missing, and verify status again. Skip Factory planning, approval and publication unless the user requests a Command Center. Code Scout needs no Factory key.


Confirm the repository checkout, intended Command Center path and requested action. Resolve paths from the working directory. Check `factory --help` and the selected subcommand's `--help` against docs/ai_factory/README.md in Evidence Scout. If the executable is missing, use `uv run --locked factory` from that project with absolute workspace paths.

For an existing center run `factory status --workspace CENTER --json`. Report ownership, drift and pending runs. For incomplete setup run `factory doctor --workspace CENTER --offline --json` and report blocking diagnostics. Resume interrupted publication only with the original plan and approval using the matching init or equip recover command. Preserve existing files.

- **Status** ends with the observed state and next action. Keep inspection read-only. For source tracing use `code-scout-cli`. For story acceptance checks invoke `factory-verify` from the engineering pack.
- **Discovery** for unresolved scope only, run `code-scout repos list --workspace PATH --format json` with the absolute workspace. Include PATH itself when it is a checkout (.git file or directory), even if only children appear. Resolve ambiguous entries with `code-scout repos show SELECTOR --workspace PATH --format json` using each returned selector. Deduplicate absolute checkout roots.
  - Start at the enclosing checkout root when inside a Git repository unless the user selected another workspace. Compare the recommendation from `factory setup --all --dry-run --json --workspace PATH` with the scan. For a root checkout with nested repositories default to the root and ask whether to include nested repositories. For one checkout under a non-Git folder recommend that checkout as ROOT. For incomplete scans review diagnostics before selecting scope.
  - For a standalone checkout or monorepo recommend one in-repo center because all packages share a checkout. No sibling is required.
  - For multiple checkouts under a non-Git folder recommend a shared workspace center at PATH for coordinated work. List repositories for selection and offer any single checkout as its own root.
  - If Code Scout is unavailable, explain the missing executable. If discovery failed, report the error. If discovery is empty after checking PATH, explain that no checkout was found. Offer manual root selection in each case.
- **Setup** reuse the design handoff and subsequent owner edits. Ask only about unresolved decisions that affect the next operation. Preserve exclusions. For a single checkout run these commands from its root. Substitute explicit workspace and repository choices for the defaults and supply `--destination` only for a custom destination.
  1. Run `factory assess --workspace . --repo . --json` with one repo argument per selected checkout. Match each draft ID to the assessment ID by workspace-relative path (for example, `construction-calculator` → `repo-1`). Resolve ambiguous matches before using those IDs.
  2. Check the installed CLI’s design schema and help. Translate catalog choices and repository references into the required mapping and design inputs. Run `factory design plan` with the assessment and mapping. Label the design **CLI-validated** only on acceptance. Report any remaining required choices.
  3. Preview the completed reviewed design with `factory init plan --workspace . --assessment assessment.json --mapping mapping.json --design reviewed.json --json`. Report the resolved destination (default `.evidence-scout/factory`) and planned files. For requested setup proceed directly to initialization.

  At each step identify each diagnostic’s affected path and check the operation result. Continue available read-only planning, including design planning when an assessment contains a warning such as one about `package-lock.json`. Call an operation blocked only when Factory rejects it or a required input is unavailable.
## Preview setup and skill packs

Inspect existing configuration and installed packs first. For a missing Code Scout configuration propose `code-scout init --workspace .` at the selected root. Use `factory setup --all --dry-run --workspace . --json` to inspect combined defaults when all four tools are relevant. Include Review Scout, Runner or other prerequisites only when needed for the selected workflow. Identify any missing tools and their installation scope.

For each recommended pack run `factory equip install --workspace . --pack PACK --scope project --dry-run --json`. Use the actual pack ID from installed help. Check contents against exclusions and existing providers. For a narrower selection use `factory equip plan --workspace CENTER --profile PROFILE --json` with a matching profile after initialization. Flag deferred previews. Show commands, paths, prerequisites, conflicts and writes together for owner approval. End preview-only requests here.

## Execute approved setup

Reuse explicit approval of the preview. Run the approved commands in dependency order, checking each result. Ask only for new writes, changed decisions or missing required authorization.

1. Initialize missing Code Scout scaffolding and approved prerequisites. Use `factory setup --all --workspace . --json` only when the entire dry run was approved. Skip components it already initialized. Preserve existing configuration.
2. For a new center run `factory init --json` from the workspace root. Factory archives the three inputs and plan under `.evidence-scout/factory/init/`. Skip `init approve` by default. If required files are missing, identify the exact inputs and continue independent approved work. Never fabricate credentials.
3. Install each approved pack by rerunning its preview command without `--dry-run`. For profile installs run `factory equip apply --workspace CENTER --plan plan.json --approval approval.json --json` with matching reviewed inputs. Limit writes to approved targets and Factory journals.
4. Verify Code Scout configuration, run `factory status --workspace CENTER --json` and inspect installed skills with `factory equip inspect --workspace . --json`. Compare actual files and skills to the approved selection. Report paths, completed operations, drift, pending recovery and any unfinished steps.
