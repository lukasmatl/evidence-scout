import json
import shlex
from pathlib import Path

from code_scout.pipeline.scan import scan_workspace
from code_scout.verification import MemberRole, begin_attempt, begin_session, verify
from review_scout.commands.cli import main
from review_scout.commands.contracts import validate
from review_scout.planning.rules import load_rules
from tests.code_scout.verification.test_verification_sessions import _policy

from ..runtime.test_baseline import repo as repo
from ..runtime.test_baseline import stage_case


def test_examples(repo, tmp_path, capsys, monkeypatch):
    doc = (Path(__file__).parents[3] / "docs/review-scout.md").read_text()
    commands, rules, claims = doc.split("~~~")[1::2]
    case = "T2"
    root, git, _ = repo
    stage_case(repo, case)
    (root / ".evidence-scout/code-scout").mkdir(parents=True)
    (root / ".evidence-scout/code-scout/config.yaml").write_text(
        "workspace:\n  id: workspace\n  name: Test\n"
        "repositories:\n  - id: workspace\n    path: .\n"
    )
    (root / "rules.json").write_text(rules[5:])
    scan_workspace(str(root))
    policy = _policy(tmp_path / "policy.toml", ("api",))
    policy.write_text(policy.read_text().replace('argv = ["true"]', 'argv = ["false"]'))
    git("branch", "-m", "topic")
    session = begin_session(
        workspace_root=tmp_path,
        repositories=(("api", "workspace", MemberRole.EDITABLE),),
        policy_path=policy,
        profile_id="default",
    )
    attempt = begin_attempt(workspace_root=tmp_path, session_id=session.id, label=case)
    run = verify(workspace_root=tmp_path, session_id=session.id, attempt_id=attempt.id)
    load_rules(root, root / "rules.json")
    capsys.readouterr()
    ids = {"RUN": run["run_id"]}
    for line, code in zip(commands.splitlines()[1:], [0, 1, 1, 0, 0], strict=True):
        args = [ids.get(a, a) for a in shlex.split(line)[1:]]
        workspace = tmp_path if "--run-id" in args else root
        assert main([*args, "--workspace", str(workspace)]) == code
        report = json.loads(capsys.readouterr().out)
        validate(report["schema"], report)
        if args[0] == "plan":
            ids["BUNDLE"] = report["bundles"][0]["id"]
        elif "--base" in args:
            assert report["status"] == "incomplete" and not report["evidence"]
        elif "--claims" in args:
            assert report["findings"][0]["kind"] == "lead"
        elif "--run-id" in args:
            assert report["observations"][0]["result"] == "fail"
            data = json.loads(
                claims[5:]
                .replace("SCOPE", report["scope"]["id"])
                .replace("REF", report["observations"][0]["ref"])
            )
            validate(data["schema"], data)
            (tmp_path / "leads.json").write_text(json.dumps(data))
