import json

import pytest

from review_scout import consent
from review_scout.commands.cli import main
from review_scout.commands.contracts import validate

from ..model.test_consent import configure
from ..runtime.test_baseline import repo as repo


@pytest.mark.parametrize(
    "flags",
    [["--spec", "x"], ["--allow-remote"], ["--profile", "missing"], ["--llm", "--llm"]],
)
def test_bad(repo, flags):
    assert main(["review", "--workspace", str(repo[0]), "--staged", *flags]) == 2


def test_profile(repo, monkeypatch, capsys):
    root, git, _ = repo
    git("commit", "--allow-empty", "-qm", "initial")
    for name in ("a", "b"):
        (root / f"{name}.ts").write_text(f"export const {name}=1;\n")
    git("add", ".")
    for k, v in configure(root / ".git", "http://localhost:1234").items():
        monkeypatch.setenv(k, v)
    calls = []

    def send(req, timeout):
        calls.append(1)
        scope = json.loads(json.loads(req.data)["messages"][1]["content"])["scope_id"]
        doc = json.dumps(dict(schema="review-claims/1", scope=scope, claims=[]))
        return json.dumps(
            dict(choices=[dict(index=0, message=dict(role="assistant", content=doc))])
        ).encode()

    monkeypatch.setattr(consent, "direct", send)
    for selector, code in [(["--staged"], 0), (["--base", "missing"], 1)]:
        assert (
            main(
                [
                    "review",
                    "--workspace",
                    str(root),
                    "--profile",
                    "audit",
                    "--format",
                    "json",
                    *selector,
                ]
            )
            == code
        )
        data = json.loads(capsys.readouterr().out)
        validate("review/1", data)
        assert data["investigation"]["status"] == data["status"]
        assert calls == [1]
