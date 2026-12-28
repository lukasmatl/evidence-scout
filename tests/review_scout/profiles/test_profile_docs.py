import json
import shlex
from pathlib import Path

from code_scout.commands.cli import RootFallbackApp
from code_scout.pipeline.scan import scan_workspace
from review_scout import consent
from review_scout.commands.cli import main
from review_scout.commands.contracts import validate

from ..analysis.test_claims import lead
from ..runtime.test_baseline import repo as repo
from ..runtime.test_baseline import stage_case


def test_walkthrough(repo, monkeypatch, capsys):
    guide = (
        Path("docs/review-scout.md")
        .read_text()
        .split("## Experimental profile review")[1]
    )
    root, git, _ = repo
    stage_case(repo, "T3")
    home = root / ".git"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("CODE_SCOUT_HOME", str(home))
    (home / "config.toml").write_text(guide.split("```toml\n")[1].split("```")[0])
    (root / ".evidence-scout/code-scout").mkdir(parents=True)
    (root / ".evidence-scout/code-scout/config.yaml").write_text(
        "workspace:\n  id: workspace\n  name: Test\n"
        "repositories:\n  - id: workspace\n    path: .\n"
    )
    scan_workspace(str(root))
    monkeypatch.chdir(root)
    calls = []

    def send(req, timeout):
        calls.append(req.full_url)
        scope = json.loads(json.loads(req.data)["messages"][1]["content"])["scope_id"]
        doc = json.dumps(dict(schema="review-claims/1", scope=scope, claims=[]))
        return json.dumps(
            dict(choices=[dict(index=0, message=dict(role="assistant", content=doc))])
        ).encode()

    monkeypatch.setattr(consent, "direct", send)
    listing, *commands = guide.split("```sh\n")[1].split("```")[0].splitlines()
    assert RootFallbackApp()(shlex.split(listing)[1:]) == 0
    assert "audit" in str(json.loads(capsys.readouterr().out)["profiles"])

    def run(index, bundle=""):
        args = shlex.split(commands[index].replace("$BUNDLE", bundle))
        code = main(args[1:])
        output = capsys.readouterr()
        assert code in (0, 1), output.err
        data = json.loads(output.out)
        validate(data["schema"], data)
        return data

    plan = run(0)
    ctx = run(1, plan["bundles"][0]["id"])
    edge = next(
        e for e in ctx["evidence"] if e.get("entity", {}).get("path") == "index.ts"
    )
    assert {c["path"] for c in edge["citations"]} == {"pricing.ts", "index.ts"}
    assert run(2)["scope"] == run(3)["scope"] == plan["scope"]
    ref = dict(
        id=edge["id"],
        repo=edge["repo"],
        side="new",
        path="index.ts",
        start=2,
        end=2,
        quote=git("show", ":index.ts").splitlines(True)[1],
    )
    (home / "claims.json").write_text(
        json.dumps(
            dict(
                schema="review-claims/1",
                scope=plan["scope"]["id"],
                claims=[lead("caller", ref)],
            )
        )
    )
    assert run(4)["findings"][0]["kind"] == "lead"
    assert calls == ["http://localhost/v1/chat/completions"]
