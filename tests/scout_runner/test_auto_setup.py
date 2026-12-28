import sys
from pathlib import Path

import pytest
from test_policy import SAMPLE, pricing  # noqa: F401

from scout_runner import wizard
from scout_runner.commands import cli


@pytest.mark.parametrize(
    "mode",
    [
        "cancel",
        "passed",
        "stdin",
        "stdout",
        "--no-setup",
        "--json",
        "--headless",
        "plan",
        "explicit",
        "preview",
        "decline",
        "eof",
        "yes",
    ],
)
def test_route(mode, pricing, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.chdir(tmp_path)
    Path("runner.toml").unlink()
    monkeypatch.setattr(sys.stdin, "isatty", lambda: mode != "stdin")
    monkeypatch.setattr(sys.stdout, "isatty", lambda: mode != "stdout")
    prd = Path("prd.json")
    if mode != "passed":
        prd.write_text(prd.read_text().replace("true", "false"))
    events = []

    def answer(label):
        events.append(label)
        if mode == "eof":
            raise EOFError
        return "yes" if mode == "yes" else "cancel"

    monkeypatch.setattr("builtins.input", answer)
    monkeypatch.setattr(
        cli, "dispatch", lambda *a, **kw: events.append("dispatch") or 0
    )
    monkeypatch.setattr(cli, "interactive", lambda *a: events.append("preview") or 0)
    args = ["plan" if mode == "plan" else "run", "--prd", "prd.json"]
    if mode.startswith("--"):
        args.append(mode)
    if mode == "explicit":
        args.extend(["--config", "missing.toml"])
    if mode == "cancel":
        assert cli.main(args)
        assert "PRD path" in events[0]
        assert not Path(".evidence-scout").exists()
        return
    if mode == "passed":
        assert cli.main(args) == 0
        assert not events
        return
    if mode not in ("preview", "decline", "eof", "yes"):
        with pytest.raises(SystemExit) as error:
            cli.main(args)
        assert error.value.code and not events
        return

    folder = Path(".evidence-scout/scout-runner")
    if mode == "preview":
        (folder.parent / "sibling").mkdir(parents=True)
    else:
        monkeypatch.setitem(sys.modules, "textual", None)

    def save(*args):
        folder.mkdir(parents=True)
        policy = folder / "runner.toml"
        policy.write_text(SAMPLE)
        return prd, policy

    monkeypatch.setattr(wizard, "select_prd", lambda *a: events.append("prd") or prd)
    monkeypatch.setattr(wizard, "select_defaults", lambda *a: ("fake",))
    monkeypatch.setattr(wizard, "review", save)
    assert cli.main(args) == int(mode == "eof")
    assert events == (
        ["prd", "preview"]
        if mode == "preview"
        else ["prd", "Start now? [y/N] "] + ["dispatch"] * (mode == "yes")
    )
    events.clear()
    assert cli.main(args) == 0
    assert events == ["preview" if mode == "preview" else "dispatch"]
