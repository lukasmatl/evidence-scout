import json

import pytest

from review_scout import consent
from review_scout.commands.cli import main
from review_scout.commands.contracts import validate

from ..runtime.test_baseline import repo as repo
from .test_consent import configure


@pytest.mark.parametrize(
    "mode",
    ["ok", "empty", "timeout", "invalid", "invented", "tools", "verdict", "scope"],
)
def test_response(repo, mode, monkeypatch, capsys):
    root, git, _ = repo
    git("commit", "--allow-empty", "-qm", "initial")
    (root / "a.ts").write_text("export const a=1;\n")
    git("add", ".")
    for key, value in configure(root / ".git", "http://localhost:1234").items():
        monkeypatch.setenv(key, value)
    calls = []

    def send(req, timeout):
        body = json.loads(req.data)
        calls.append((body, timeout))
        if mode == "timeout":
            raise TimeoutError("private")
        data = json.loads(body["messages"][1]["content"])
        claim = dict(
            id="m",
            trigger="t",
            behavior="b",
            consequence="c",
            next="n",
            refs=["fake" if mode == "invented" else data["evidence"][0]["id"]],
        )
        if mode == "verdict":
            claim["approved"] = True
        doc = dict(
            schema="review-claims/1",
            scope="bad" if mode == "scope" else data["scope_id"],
            claims=[] if mode == "empty" else [claim],
        )
        msg = dict(
            role="assistant",
            content="private" if mode == "invalid" else json.dumps(doc),
        )
        if mode == "tools":
            msg["tool_calls"] = [{}]
        return json.dumps(dict(choices=[dict(index=0, message=msg)])).encode()

    monkeypatch.setattr(consent, "direct", send)
    code = main(
        ["review", "--workspace", str(root), "--staged", "--llm", "--format", "json"]
    )
    out = capsys.readouterr().out
    report = json.loads(out)
    validate("review/1", report)
    ((body, timeout),) = calls
    assert 0 < timeout <= 3600 and body["max_tokens"] <= 4096
    assert (
        body["stream"] is False
        and "tools" not in body
        and body["response_format"]["type"] == "json_object"
    )
    assert code == int(mode not in ("ok", "empty")) and "private" not in out
    assert bool(report["findings"]) == (mode == "ok")
