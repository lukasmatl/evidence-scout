import json
import subprocess


def test_installed_commands(installed_python, tmp_path):
    python = installed_python
    root = tmp_path / "repo"
    root.mkdir()
    env = dict(
        PATH="/usr/bin:/bin",
        HOME=str(tmp_path),
        CODE_SCOUT_HOME=str(tmp_path / "state"),
        GIT_TERMINAL_PROMPT="0",
        PYTHONDONTWRITEBYTECODE="1",
    )

    def run(*args, code=0):
        result = subprocess.run(args, cwd=root, env=env, capture_output=True, text=True)
        assert result.returncode == code, (result.stdout, result.stderr)
        return result.stdout.strip()

    run("git", "init")
    src = tmp_path / "src"
    src.mkdir()
    sample = src / "sample.py"
    sample.write_text(
        "from api import save, valid\n"
        + "".join(f"def f{i}(x):\n    if valid(x): save(x)\n" for i in range(4))
    )
    (root / "a").write_text("fixture")
    run("git", "add", "a")
    run(
        "git",
        "-c",
        "user.name=Test",
        "-c",
        "user.email=t@example.org",
        "commit",
        "-m",
        "wheel fixture",
    )
    cli = python.parent / "code-scout"
    assert str(python) in cli.read_text().splitlines()[0]
    run(
        python,
        "-I",
        "-c",
        """
import code_scout, sys
from pathlib import Path
assert Path(code_scout.__file__).is_relative_to(sys.prefix)
from code_scout.workspace.config import create_workspace_config
create_workspace_config(Path.cwd().parent)
""",
    )

    def call(*args, code=0):
        return json.loads(
            run(cli, *args, "--workspace", tmp_path, "--format", "json", code=code)
        )

    assert "repo" in json.dumps(call("repos", "list"))
    assert "repo" in json.dumps(call("repos", "show", "repo"))
    assert call("repos", "history", "repo")["commits"][0]["subject"] == "wheel fixture"

    def scan():
        return run(
            python,
            "-I",
            "-c",
            """
from code_scout.pipeline.scan import scan_workspace
print(scan_workspace("..", extractor="package_metadata").snapshot_id)
""",
        )

    baseline = scan()
    sample.write_text(sample.read_text() + "def bypass(x): save(x)\n")
    snapshot = scan()
    selection = ["--snapshot", snapshot]
    (candidate,) = call("invariant", "discover", "--scope", "src", *selection)[
        "candidates"
    ]
    assert candidate["counts"] == dict(supported=4, unknown=0, bypass=1)
    rules = tmp_path / "rules.json"
    rules.write_text(json.dumps(dict(version=1, rules=[candidate["rule"]])))
    for command, args in [
        ("check", selection),
        ("diff", ["--from", baseline, "--to", snapshot]),
    ]:
        report = call("invariant", command, "--rules", rules, *args, code=1)
        assert "sample.py" in json.dumps(report)


def test_installed_sync(installed_python, tmp_path):
    bin_dir = installed_python.parent
    env = dict(
        PATH="/usr/bin:/bin",
        HOME=str(tmp_path),
        CODE_SCOUT_HOME=str(tmp_path / "state"),
        UV_OFFLINE="1",
        GIT_TERMINAL_PROMPT="0",
        PYTHONDONTWRITEBYTECODE="1",
    )

    def invoke(*args, expected=0):
        result = subprocess.run(
            args, cwd=tmp_path, env=env, capture_output=True, text=True
        )
        assert result.returncode == expected, (result.stdout, result.stderr)
        return result.stdout

    invoke(bin_dir / "review-scout", "--help")
    invoke(bin_dir / "code-scout", "--help")
    assets = json.loads(
        invoke(
            installed_python,
            "-I",
            "-c",
            """
import json
from ai_factory.resources.asset_store import verify_assets
print(json.dumps({key: value.hex() for key, value in verify_assets().items()
                  if key.startswith("assets/skills/")}))
""",
        )
    )
    catalog = json.loads(bytes.fromhex(assets["assets/skills/catalog.json"]))
    entries = {item["name"]: item for item in catalog["skills"]}
    target = tmp_path / ".agents/skills"
    args = (
        bin_dir / "factory",
        "equip",
        "install",
        "--scope",
        "project",
        "--workspace",
        tmp_path,
        "--pack",
        "code_scout",
    )
    assert not target.exists()
    for _ in range(2):
        invoke(*args)
        for suffix in (
            "git-history",
            "repo-discovery",
            "invariant-discovery",
            "invariant-verification",
        ):
            name = "code-scout-" + suffix
            prefix = f"assets/skills/code_scout/{name}/"
            assert entries[name]["pack"] == "code_scout"
            assert entries[name]["path"] == prefix + "SKILL.md"
            for filename in ("SKILL.md", "agents/openai.yaml"):
                if filename == "agents/openai.yaml" and prefix + filename not in assets:
                    assert not (target / name / filename).exists()
                    continue
                assert (target / name / filename).read_bytes() == bytes.fromhex(
                    assets[prefix + filename]
                )
    edited = target / "code-scout-git-history/SKILL.md"
    edited.write_text("local edit")
    invoke(*args, expected=2)
    assert edited.read_text() == "local edit"
