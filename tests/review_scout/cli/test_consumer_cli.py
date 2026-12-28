import json

import pytest

from code_scout.pipeline.scan import scan_workspace
from review_scout.commands.cli import main
from review_scout.commands.contracts import validate

from ..analysis.test_claims import lead
from ..runtime.test_baseline import repo as repo
from ..runtime.test_baseline import stage_case


@pytest.mark.parametrize("base", [False, True])
def test_consumer(repo, capsys, base):
    root, git, _ = repo
    stage_case(repo, "T3")
    (root / ".evidence-scout/code-scout").mkdir(parents=True)
    (root / ".evidence-scout/code-scout/config.yaml").write_text(
        "workspace:\n  id: workspace\n  name: Test\n"
        "repositories:\n  - id: workspace\n    path: .\n"
    )
    selector = ["--staged"]
    if base:
        git("commit", "-qm", "candidate")
        selector = ["--base", "HEAD~1"]
    (root / "index.ts").write_text("dirty\nambient\n")
    scan_workspace(str(root))

    def call(command, *args):
        code = main(
            [command, "--workspace", str(root), "--format", "json", *selector, *args]
        )
        output = capsys.readouterr()
        assert code in (0, 1), output.err
        doc = json.loads(output.out)
        validate(doc["schema"], doc)
        return doc

    plan = call("plan")
    bundle = plan["bundles"][0]
    ctx = call("context", "--bundle", bundle["id"])
    edge = next(
        e for e in ctx["evidence"] if e.get("entity", {}).get("path") == "index.ts"
    )
    assert edge["id"] in bundle["evidence"]
    assert {c["path"] for c in edge["citations"]} == {"pricing.ts", "index.ts"}
    quote = git("show", ":index.ts").splitlines(True)[1]
    ref = dict(
        id=edge["id"],
        repo=edge["repo"],
        side="new",
        path="index.ts",
        start=2,
        end=2,
        quote=quote,
    )
    (root / "index.ts").write_text("dirty\nambient\n")
    refs = [
        ref,
        dict(ref, id="0" * 64),
        dict(ref, path="other.ts"),
        dict(ref, quote="ambient\n"),
        dict(ref, quote=quote + "!"),
    ]
    path = root / ".git/claims.json"
    current = call("review")
    assert current["scope"] == plan["scope"]
    path.write_text(
        json.dumps(
            dict(
                schema="review-claims/1",
                scope=plan["scope"]["id"],
                claims=[lead(str(i), r) for i, r in enumerate(refs)],
            )
        )
    )
    report = call("review", "--claims", str(path))
    assert len(report["rejected"]) == 4
    assert report["findings"][0]["kind"] == "lead"
    assert (
        main(["context", "--workspace", str(root), *selector, "--bundle", "0" * 64])
        == 2
    )
    assert "stale bundle" in capsys.readouterr().err
