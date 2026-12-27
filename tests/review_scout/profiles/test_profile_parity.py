import json
import subprocess
import sys
from unittest.mock import Mock

from code_scout.runtime.config import load_global_config
from review_scout import consent
from review_scout.commands.cli import main
from scout_core.config import resolve_profile
from scout_core.transport import complete_chat

from ..runtime.test_baseline import repo as repo
from ..runtime.test_baseline import stage_case


def test_parity(repo, monkeypatch, capsys):
    root, git, _ = repo
    stage_case(repo, "T3")
    home = root / ".git"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("CODE_SCOUT_HOME", str(home))
    subprocess.run(
        [
            sys.executable,
            "-c",
            """
import sys, json
from pathlib import Path
def audit(event,args):
    if event.startswith("socket.") or (event=="open" and
            str(args[0]).endswith("config.toml")):
        raise AssertionError(event)
    if event=="subprocess.Popen":
        assert Path(args[0]).name=="git"
sys.addaudithook(audit)
from review_scout.commands.cli import main
from review_scout.commands.contracts import validate
def snapshot():
    return {p:p.read_bytes() for p in Path(sys.argv[1]).rglob("*") if p.is_file()}
before=snapshot()
import contextlib,io
for command in ("plan","context","review"):
    with contextlib.redirect_stdout(io.StringIO()) as stream:
        extra=["--bundle",bundle] if command=="context" else []
        code=main([command,"--workspace",sys.argv[1],"--staged","--format","json",*extra])
    assert code==int(bool(extra))
    data=json.loads(stream.getvalue())
    validate(data["schema"],data)
    if command=="plan":
        bundle=data["bundles"][0]["id"]
    assert snapshot()==before
""",
            str(root),
        ],
        check=True,
        env={
            "HOME": str(home),
            "CODE_SCOUT_HOME": str(home),
            "PYTHONPATH": "src",
            "OPENAI_MODEL": "invalid/model",
            "PYTHONDONTWRITEBYTECODE": "1",
        },
    )
    path = home / "config.toml"
    path.write_text("""[engines.fast.model]
model="fast"
base_url="http://localhost/v1"
[engines.verify.sub_model]
model="sub"
base_url="http://localhost/v1"
[engines.verify.root_model]
model="audit-model"
base_url="https://example.test/v1"
api_key_env="RV_KEY"
timeout_seconds=17
parameters={temperature=0.2}
[profiles.audit]
target="verify.root_model"
""")
    monkeypatch.setenv("RV_KEY", "dummy")
    target = load_global_config(require_secrets=False).verify.root_model
    assert (
        target
        == resolve_profile("reasoning").target
        == consent.select(profiles=["audit"], allow_remote=1).target
    )
    assert target.api_key_env == "RV_KEY"
    assert consent.complete_chat is complete_chat

    def send(req, timeout):
        assert timeout == 17
        body = json.loads(req.data)
        assert body["temperature"] == 0.2 and body["model"] == target.model
        assert req.get_header("Authorization") == "Bearer dummy"
        scope = json.loads(body["messages"][1]["content"])["scope_id"]
        doc = json.dumps(dict(schema="review-claims/1", scope=scope, claims=[]))
        return json.dumps(
            dict(choices=[dict(index=0, message=dict(role="assistant", content=doc))])
        ).encode()

    spy = Mock(side_effect=send)
    monkeypatch.setattr(consent, "direct", spy)
    args = ["review", "--workspace", str(root), "--staged", "--format", "json"]
    assert main(args) == 0
    assert main([*args, "--profile", "audit"]) == 1
    spy.assert_not_called()
    assert main([*args, "--profile", "audit", "--allow-remote"]) == 0
    spy.assert_called_once()
