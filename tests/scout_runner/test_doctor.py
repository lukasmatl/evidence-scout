import json

from scout_runner.commands.cli import main


def test_selected_help(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("PATH", str(tmp_path))
    args = ["doctor", "--provider", "codex", "--json"]
    assert main(args) == 2
    capsys.readouterr()
    binary = tmp_path / "codex"
    for flag, status in [("--json-extra", 2), ("--json", 0)]:
        binary.write_text(f"""#!/bin/sh
case "$*" in
--version) echo v1 ;;
"exec --help") echo "{flag} --sandbox" ;;
*) exit 1 ;;
esac
""")
        binary.chmod(0o700)
        assert main(args) == status
        report = json.loads(capsys.readouterr().out)
        assert report["available"] == (status == 0)
