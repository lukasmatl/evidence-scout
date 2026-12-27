import json
import subprocess

import pytest

from code_scout.commands.cli import RootFallbackApp, app


@pytest.mark.parametrize("cli", [RootFallbackApp(), app])
def test_show(cli, tmp_path, capsys):
    for folder in ("a/lib", "b/lib"):
        subprocess.run(["git", "init", "-q", folder], cwd=tmp_path, check=True)
    root = tmp_path / "a/lib"
    (root / "package.json").write_text(
        '{"name":"web","description":"Frontend","workspaces":["apps/*"]}'
    )
    (root / "README.md").write_text("[![CI](x)](y)\n" * 10 + "Client\n")
    (tmp_path / "b/lib/package.json").write_text("{")

    def run(*args, expected=0):
        try:
            code = cli(
                ["repos", *args, "--workspace", str(tmp_path), "--format", "json"]
            )
        except SystemExit as exc:
            code = exc.code
        assert (code or 0) == expected
        if not expected:
            return json.loads(capsys.readouterr().out)

    rows = run("list")["checkouts"]
    assert rows[0]["purpose"] == "Frontend"
    assert rows[1]["purpose"] == "unknown"
    run("show", "lib", expected=2)
    info = run("show", rows[0]["selector"])
    assert info["root"] == str(root)
    assert info["name"] == "web"
    assert info["package_type"] == "monorepo"
    assert info["conflict"] and info["descriptions"][1]["lines"] == [11, 11]
    assert run("show", rows[1]["selector"])["limitations"]
