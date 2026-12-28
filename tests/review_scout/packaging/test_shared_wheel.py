import json
import subprocess

from ..model.test_consent import configure
from ..runtime.test_baseline import repo as repo
from ..runtime.test_baseline import stage_case


def test_shared_wheel(repo, tmp_path, installed_python):
    python = installed_python
    root, _, _ = repo
    stage_case(repo, "T3")
    (root / ".evidence-scout/code-scout").mkdir(parents=True)
    (root / ".evidence-scout/code-scout/config.yaml").write_text(
        "workspace:\n  id: workspace\n  name: Test\n"
        "repositories:\n  - id: workspace\n    path: .\n"
    )
    env = dict(
        configure(root / ".git", "http://localhost:1234"),
        HOME=str(tmp_path / "home"),
        PATH="/usr/bin:/bin",
        PYTHONDONTWRITEBYTECODE="1",
    )

    def run(*args, code=0):
        result = subprocess.run(args, cwd=root, env=env, text=True, capture_output=True)
        assert result.returncode == code, (result.stdout, result.stderr)
        return result.stdout

    run(
        python,
        "-I",
        "-c",
        "import scout_core,ai_factory,code_scout,review_scout; "
        "from code_scout.pipeline.scan import scan_workspace; scan_workspace('.')",
    )
    cli = python.parent / "review-scout"

    def call(command, *args, code=0):
        output = run(cli, command, *args, "--format", "json", code=code)
        run(
            python,
            "-I",
            "-c",
            "import json,sys; from review_scout.commands.contracts import validate; "
            "doc=json.loads(sys.argv[1]); validate(doc['schema'],doc)",
            output,
        )
        return json.loads(output)

    call("context", "--base", "missing", "--bundle", "0" * 64, code=1)
    bundle = call("plan", "--staged")["bundles"][0]
    ctx = call("context", "--staged", "--bundle", bundle["id"], code=1)
    assert any(e.get("entity", {}).get("path") == "index.ts" for e in ctx["evidence"])
    run(
        python,
        "-I",
        "-c",
        """
import json
from review_scout import consent
from review_scout.commands.cli import main
calls=[]
def send(req,timeout):
    calls.append(1)
    scope=json.loads(json.loads(req.data)["messages"][1]["content"])["scope_id"]
    doc=json.dumps(dict(schema="review-claims/1",scope=scope,claims=[]))
    message=dict(role="assistant",content=doc)
    return json.dumps(dict(choices=[dict(index=0,message=message)])).encode()
consent.direct=send
assert main(["review","--staged","--profile","audit","--format","json"]) in (0,1)
assert calls==[1]
""",
    )
