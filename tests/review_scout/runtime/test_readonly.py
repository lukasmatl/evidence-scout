import json
import socket
import subprocess

import pytest

from code_scout.pipeline.scan import scan_workspace
from code_scout.verification import MemberRole, begin_attempt, begin_session, verify
from review_scout.commands import cli
from tests.code_scout.verification.test_verification_sessions import _policy

from ..analysis.test_rules import RULE, manifest
from .test_baseline import repo as repo
from .test_baseline import stage_case


@pytest.mark.parametrize("retained", [False, True])
def test_readonly(repo, tmp_path, monkeypatch, capsys, retained):
    case = "T2"
    root, git, _ = repo
    stage_case(repo, case)
    (root / ".evidence-scout/code-scout").mkdir(parents=True)
    (root / ".evidence-scout/code-scout/config.yaml").write_text(
        "workspace:\n  id: workspace\n  name: Test\n"
        "repositories:\n  - id: workspace\n    path: .\n"
    )
    scan_workspace(str(root))
    session = begin_session(
        workspace_root=tmp_path,
        repositories=(("api", "workspace", MemberRole.EDITABLE),),
        policy_path=_policy(tmp_path / "policy.toml", ("api",)),
        profile_id="default",
    )
    attempt = begin_attempt(workspace_root=tmp_path, session_id=session.id, label=case)
    run = verify(workspace_root=tmp_path, session_id=session.id, attempt_id=attempt.id)

    def deny(*args, **kwargs):
        pytest.fail("unexpected execution")

    for key in list(__import__("os").environ):
        if key.endswith("_API_KEY"):
            monkeypatch.delenv(key)
    monkeypatch.setenv("OPENAI_MODEL", "invalid/model")
    monkeypatch.setattr(socket.socket, "connect", deny)
    for name in ("verify", "finish_session", "finish_attempt"):
        monkeypatch.setattr("code_scout.verification.service." + name, deny)
    monkeypatch.setattr("code_scout.pipeline.scan.scan_workspace", deny)
    original = subprocess.Popen

    def local(argv, *args, **kwargs):
        assert str(argv[0]).endswith("git")
        return original(argv, *args, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", local)

    def snapshot():
        return {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}

    before = snapshot()
    selector = ["--run-id", run["run_id"]] if retained else ["--staged"]
    args = [
        "--workspace",
        str(tmp_path if retained else root),
        "--format",
        "json",
        *selector,
    ]
    bundle = ""
    for command in ("plan", "context", "review"):
        extra = ["--bundle", bundle] if command == "context" else []
        assert cli.main([command, *args, *extra]) == int(bool(extra) and not retained)
        out = json.loads(capsys.readouterr().out)
        if command == "plan":
            bundle = out["bundles"][0]["id"]
        assert snapshot() == before
    if retained:
        render = cli.review_run

        def invalidate(*args):
            (
                tmp_path
                / ".code-scout/verification/runs"
                / run["run_id"]
                / "candidate.json"
            ).unlink()
            return render(*args)

        monkeypatch.setattr(cli, "review_run", invalidate)
        assert cli.main(["review", *args]) == 1
        assert json.loads(capsys.readouterr().out)["evidence"] == []


@pytest.mark.parametrize("race", ["index", "ref", "rules"])
def test_race(repo, monkeypatch, capsys, race):
    root, git, _ = repo
    stage_case(repo, "T3")
    rules = root / "rules.json"
    rules.write_text(manifest(RULE))
    original = cli.review_git

    def change(*args):
        report = original(*args)
        if race == "index":
            git("add", "rules.json")
        elif race == "ref":
            git("commit", "-qm", "advance")
        else:
            rules.write_text(manifest(dict(RULE, revision="2")))
        return report

    monkeypatch.setattr(cli, "review_git", change)
    assert (
        cli.main(
            [
                "review",
                "--workspace",
                str(root),
                "--staged",
                "--rules",
                str(rules),
                "--format",
                "json",
            ]
        )
        == 1
    )
    captured = capsys.readouterr()
    assert captured.err
    assert json.loads(captured.out)["evidence"] == []
