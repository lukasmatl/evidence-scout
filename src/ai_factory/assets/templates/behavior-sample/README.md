# Optional behavioral verification example

Run these commands from the generated center's `behavior-sample/` directory.
The sample is independent of the center's mapped project repositories.
Its price document, observer, request and reference are synthetic controls.
The bundled reference contains illustrative source identities and is suitable
for this exercise only.

With the combined Factory and Code Scout installation on PATH:

```sh
code-scout behavior compare --profile demo --workspace . --format json
git init repo
git -C repo add README.md
git -C repo -c user.name=Sample -c user.email=sample@example.invalid commit -m sample
code-scout change session begin --workspace . --repo sample=repo --policy verification.toml --profile demo --format json
code-scout change begin SAMPLE --workspace . --session SESSION_ID --format json
code-scout change verify CHANGE_ID --workspace . --format json
```

Substitute the returned session and change IDs. The required gate runs the
exact argv in verification.toml from this directory. The initial comparison
exits 0. Change the price in outputs/price.json to 101 and repeat verification
to observe exit 1 and a retained difference. Restore 100 and verify again.

Before adapting the example to real behavior, review the scenario, observer,
fixture and protected paths. Collect observations from a controlled known-good
source and prepare a manifest with its full source revision, content SHA-256,
observer SHA-256, scenario definition digest (from load_behavior), and complete
observations with fixture digests and assertion health. Stage a proposal:

```sh
code-scout behavior capture --profile demo --workspace . --manifest /path/to/observations.json --output /path/outside/workspace/proposals --format json
```

Independently review the source identity, original observation bytes, fixture,
health and coverage. Copy the approved bundle to reviewed/baseline.json and
set its SHA-256 in behavior.toml before admitting a new native session.
Capture never promotes a reference automatically. Changes to protected inputs
require fresh review and session admission. Use secret-free local data.
Human review remains necessary for criteria beyond the measured behavior.

These example files are authored for the combined Scout project and reuse its
synthetic behavior qualification fixture.
