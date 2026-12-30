# Local founder rehearsal

Run from implementation/evidence-scout. The first check compares catalog and packaged bytes, previews writes and repeats installation beside a local skill. The suite replays the synthetic examples with deterministic assertions.

```sh
.venv/bin/python -c "from ai_factory.resources.asset_store import verify_assets; verify_assets()"
.venv/bin/python -m pytest -q tests/ai_factory/commercial
project=$(mktemp -d)
.venv/bin/python - "$project" <<'PY'
import sys
from ai_factory.equip.install_skills import install_skills
options = dict(workspace=sys.argv[1], pack="commercial")
for preview in (True, False, False):
    errors, result = install_skills({**options, "dry-run": preview})
    assert not errors, errors
    print(result["skills"])
PY
ls "$project/.agents/skills"
```

Open the temporary project as the agent workspace. Read each installed SKILL.md and use its worked examples with the checkout interpreter for Python helpers. Keep each example's fixture IDs together. The tests check stages independently.

1. Founder owns source notes and permissions. Use account-brief on a fictitious shop with missed enquiries. Carry account, offer and run IDs into discovery-plan. Use campaign-draft for a private outreach example with authorized proof only.
2. Demo owner runs demo-config with synthetic records and retains creation time separately. Redact names, contacts and credentials from captures. Use demo-verify with a missing viewport report to force a block. At the seven-day example deadline discard the preview and regenerate from fresh inputs. Correct missing evidence and rerun verification before showing it.
3. **Founder feedback milestone after US-006.** Review the blocked rehearsal and fallback locally while Ralph continues. Use call-prep with the discovery agenda and skip the blocked exercise. Founder records synthetic answers and checks call-review scores. For a qualified example scope-proposal yields a €5,500 draft in two €2,750 payments without credit. Keep incomplete cases in discovery.
4. Start delivery-plan separately with its synthetic accepted quote revision 3 and OK3. Delivery owns factory-tickets slices, ralph-tui-create-json input and factory-story assignments. QA uses the separate release-evidence fixture with factory-verify results. Rerun failing cases against the agreed revision and environment before refreshing draft handover.
5. Founder runs daily with synthetic dated events and checks first payments against the ledger. Remove temporary records after rehearsal.

Hosted previews, outbound integrations and the separate reformas template are deferred.
