import json
import subprocess

import pytest

from code_scout.commands.cli import RootFallbackApp, app


@pytest.mark.parametrize("cli", [app, RootFallbackApp()])
def test_inventory(cli, tmp_path, capsys, monkeypatch):
    def run(*args):
        try:
            assert cli(["repos", "list", "--workspace", str(tmp_path), *args]) in (
                None,
                0,
            )
        except SystemExit as exc:
            assert exc.code == 0
        return capsys.readouterr().out

    assert "--max-depth" in run("--help")
    assert json.loads(run("--format", "json"))["checkouts"] == []
    for path in (".", "a b/project", "other/project"):
        subprocess.run(["git", "init", "-q", path], cwd=tmp_path, check=True)
    (tmp_path / "broken").mkdir()
    (tmp_path / "broken/.git").write_text("gitdir: missing")
    (tmp_path / "alias").symlink_to(tmp_path / "other")
    original = type(tmp_path).iterdir

    def entries(path):
        if path.name == "blocked":
            raise PermissionError
        return original(path)

    (tmp_path / "blocked").mkdir()
    monkeypatch.setattr(type(tmp_path), "iterdir", entries)
    raw = run("--format", "json")
    assert raw == run("--format", "json")
    data = json.loads(raw)
    assert data["truncated"] is False
    assert data["reasons"] == [
        "inspection failed: blocked",
        "invalid checkout: broken",
        "symlink: alias",
    ]
    rows = data["checkouts"]
    assert [row["path"] for row in rows] == [".", "a b/project", "other/project"]
    assert len({row["selector"] for row in rows}) == 3
    output = run()
    for row in rows:
        assert f"{row['selector']}  {row['path']}" in output
    assert all(reason in output for reason in data["reasons"])
    for option, value in [("--max-depth", "0"), ("--max-checkouts", "1")]:
        limited = json.loads(run("--format", "json", option, value))
        assert limited["truncated"] and limited["checkouts"] == rows[:1]
