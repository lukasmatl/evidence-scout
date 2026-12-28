#!/bin/zsh
# Run with the installed wheel environment as the only argument.
set -euo pipefail
export PATH="${1:A}/bin:$PATH"
HOME=$(mktemp -d)
export HOME
unset PYTHONPATH CODE_SCOUT_HOME
cd "$HOME"
python -m ai_factory.resources.asset_store
code-scout config init
for repo in a b; do
  mkdir "$repo"
  cd "$repo"
  git init -q
  echo 'export function storage() { return 1 }' >example.ts
  git add example.ts
  git -c user.name=Scout -c user.email=scout@example.org commit -qm initial
  echo "storage();" >>example.ts
  git add example.ts
  code-scout init
  code-scout scan
  python - <<'PY' >runnerid
from pathlib import Path
from scout_runner.storage.journal import Run,open_journal
with open_journal(Path.cwd(), Run('input','config','start','deadline','active')) as j:
 print(j.run_id)
PY
  for pass in 1 2; do
    code-scout -q storage --engine static | grep 'example.ts'
    review-scout plan --staged --format json > plan.out
    grep -i example.ts plan.out >/dev/null
    factory assess --workspace . --json >../assessment.json
    scout-runner status "$(cat runnerid)" >../status.json
    test "$(ls -A .evidence-scout)" = code-scout
    test ! -e .code-scout
    test ! -e .factory
  done
  cd ..
done
test ! -e .code-scout
test ! -e .local/state/scout-runner
python - <<'PY'
from pathlib import Path
import hashlib,os
root=Path.home()/'.evidence-scout'
assert set(root.iterdir())=={root/'code-scout',root/'scout-runner'}
runner=root/'scout-runner'
expected=set()
for repo in ['a','b']:
 p=(Path.cwd()/repo).resolve()
 part=runner/hashlib.sha256(os.fsencode(p)).hexdigest()
 expected.add(part)
 assert (part/((p/'runnerid').read_text().strip()+'.sqlite')).is_file()
assert {x for x in runner.iterdir() if x.is_dir()}==expected
PY
cd a
mkdir .factory
echo '{}' >.factory/intent.json
python -m scout_core.migration --workspace . --apply
test -f .evidence-scout/factory/intent.json
backups=(.evidence-scout/.migration-*)
test "${#backups}" = 1
test -f "$backups[1]/factory/intent.json"
test "$(ls -A .evidence-scout | wc -l | tr -d " ")" = 3
cd ..
cat >policy.toml <<'POL'
schema_version = 1
[profiles.default.repositories.api]
[[profiles.default.steps]]
id = "api-check"
scope = "repository"
repository = "api"
argv = ["true"]
POL
python - <<'PY' >runid
from pathlib import Path
from code_scout.verification import MemberRole,begin_session,begin_attempt,verify
root=Path.cwd()
s=begin_session(workspace_root=root,repositories=(("api","b",MemberRole.EDITABLE),),policy_path=root/"policy.toml",profile_id="default")
a=begin_attempt(workspace_root=root,session_id=s.id,label="check")
print(verify(workspace_root=root,session_id=s.id,attempt_id=a.id)["run_id"])
PY
review-scout plan --run-id "$(cat runid)" --format json > retained.json
grep -F "$(cat runid)" retained.json >/dev/null
