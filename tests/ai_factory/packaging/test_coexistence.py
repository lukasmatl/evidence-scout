"""Exercise the installed distribution outside the source tree."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

from ai_factory.resources.asset_store import ASSET_ROOT, MANIFEST, verify_assets
from ai_factory.utils.serialization import encode

from ..setup.test_design import image
from ..setup.test_init_plan import reviewed_setup
from ..setup.test_init_publication import assert_tree
from ..setup.test_setup_transaction import KEY, sign

SCOUT = Path(__file__).resolve().parents[3]


def run(argv, cwd, env=None, *, check=True):
    return subprocess.run(
        argv,
        cwd=cwd,
        env=env,
        check=check,
        capture_output=True,
        text=True,
        timeout=120,
    )


def build(project, output):
    run(["uv", "lock", "--check", "--offline"], project)
    run(["uv", "build", "--wheel", "--offline", "--out-dir", str(output)], project)
    (wheel,) = output.glob("*.whl")
    return wheel


def install(tmp, name, project, wheel):
    root = tmp / name
    root.mkdir()
    venv = root / "env"
    run(["uv", "venv", "--python", sys.executable, str(venv)], root)
    python = venv / "bin/python"
    home = root / "home"
    home.mkdir()
    env = {
        "HOME": str(home),
        "PATH": f"{venv / 'bin'}:/usr/bin:/bin",
        "LANG": "C",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_AUTHOR_DATE": "2025-01-01T00:00:00Z",
        "GIT_COMMITTER_DATE": "2025-01-01T00:00:00Z",
    }
    # Keep uv's cache available during installation only.
    run(
        [
            "uv",
            "sync",
            "--locked",
            "--offline",
            "--no-dev",
            "--no-install-project",
            "--inexact",
        ],
        project,
        {**os.environ, "UV_PROJECT_ENVIRONMENT": str(venv)},
    )
    run(
        [
            "uv",
            "pip",
            "install",
            "--offline",
            "--no-deps",
            "--python",
            str(python),
            str(wheel),
        ],
        root,
    )
    run(["uv", "pip", "check", "--python", str(python)], root)
    return root, python, env


def inventory(root, python, env):
    code = """
import importlib.metadata as m
import importlib.util
import json
packages = {}
for d in m.distributions():
    packages[d.metadata['Name'].lower().replace('_', '-')] = {
        'version': d.version,
        'requires': d.requires or [],
        'entry_points': {e.name: e.value for e in d.entry_points
                         if e.group == 'console_scripts'},
        'license': d.metadata.get('License-Expression') or d.metadata.get('License'),
        'license_files': [str(f) for f in d.files or () if 'license' in str(f).lower()],
    }
modules = {}
for name in ('ai_factory', 'code_scout', 'review_scout', 'scout_core', 'scout_runner'):
    spec = importlib.util.find_spec(name)
    if spec:
        module = __import__(name)
        modules[name] = module.__file__
print(json.dumps({'packages': packages, 'modules': modules}, sort_keys=True))
"""
    data = json.loads(run([str(python), "-I", "-c", code], root, env).stdout)
    assert all(
        Path(path).is_relative_to(root / "env") for path in data["modules"].values()
    )
    return data


def verification(root, env):
    workspace = root / "workspace"
    run(
        [
            "sh",
            str(SCOUT / "tests/code_scout/fixtures/change-verification/bootstrap.sh"),
            str(workspace),
        ],
        root,
        env,
    )

    def cli(*args):
        result = run(
            [
                "code-scout",
                "change",
                *args,
                "--workspace",
                str(workspace),
                "--format",
                "json",
            ],
            root,
            env,
            check=False,
        )
        return result

    def successful(*args):
        result = cli(*args)
        assert result.returncode == 0, (result.stdout, result.stderr)
        return json.loads(result.stdout)

    session = successful(
        "session",
        "begin",
        "--repo",
        "api=api",
        "--repo",
        "client=client",
        "--reference-repo",
        "schemas=schemas",
        "--policy",
        "verification.toml",
        "--profile",
        "demo",
    )["session_id"]
    change = successful("begin", "A", "--session", session)["change_id"]
    api = workspace / "api/src/state.txt"
    client = workspace / "client/src/state.txt"
    legacy = workspace / "api/src/legacy.txt"
    original = legacy.read_bytes()
    legacy.unlink()
    api.write_text("api=1\ndirty-before-session=yes\ncontract=trial\n")
    failed = cli("verify", change)
    failure = json.loads(failed.stdout)
    assert failed.returncode != 0 and failure["outcome"] == "FAILED"
    api.write_text("api=1\ndirty-before-session=yes\ncontract=ready\n")
    client.write_text("client=1\ndirty-before-session=yes\ncontract=ready\n")
    passed = successful("verify", change)
    assert passed["outcome"] == "VERIFIED"
    run_id = passed["run_id"]
    api.write_text(api.read_text() + "extra=unverified\n")
    stale = cli("finish", change, "--run", run_id)
    assert stale.returncode != 0
    evidence = successful("evidence", run_id)
    assert evidence["current_applicability"]["status"] == "different"
    api.write_text("api=1\ndirty-before-session=yes\ncontract=ready\n")
    finish = successful("finish", change, "--run", run_id)
    assert finish["current_applicability"]["status"] == "matches"
    shown = successful("show", change)
    # Compare stable public observations, retaining the exact dirty before image.
    members = [m["comparison"] for m in shown["comparisons"]["recorded_head"]]
    deletion = next(
        d
        for m in members
        if m["member_id"] == "api"
        for d in m["deltas"]
        if d["path"] == "src/legacy.txt"
    )
    assert deletion["kind"] == "added"
    assert deletion["after_source"]["sha256"] == hashlib.sha256(original).hexdigest()
    assert deletion["before_source"] is None
    assert not legacy.exists()
    retained = (
        workspace / ".evidence-scout/code-scout/verification"
        / deletion["after_source"]["blob"]
    )
    assert retained.read_bytes() == original
    final = successful("session", "verify", session)
    assert final["outcome"] == "VERIFIED"
    completed = successful("session", "finish", session, "--run", final["run_id"])
    assert completed["current_applicability"]["status"] == "matches"
    assert (
        run(["git", "status", "--porcelain"], workspace / "schemas", env).stdout == ""
    )
    dirty = run(["git", "status", "--porcelain"], workspace / "api", env).stdout
    assert " M src/state.txt" in dirty
    gates = [
        [(g["id"], g["required"], g["outcome"], g["exit_code"]) for g in r["gates"]]
        for r in (failure, passed, final)
    ]
    assert [g[3] for g in gates[0]][:2] == [0, 0]
    assert gates[0][2][0] == "cross-repository-contract"
    assert gates[0][2][1] and gates[0][2][3] != 0
    return {
        "failed_exit": failed.returncode,
        "stale_exit": stale.returncode,
        "gates": gates,
        "dirty": dirty,
        "members": members,
        "stale": evidence["current_applicability"]["status"],
    }


def setup_recovery(root, python, env):
    workspace = root / "setup"
    workspace.mkdir()
    folder, values, _ = reviewed_setup(workspace)
    before = image(folder / "checkout")
    result = run(
        [
            "factory",
            "--json",
            "init",
            "plan",
            "--workspace",
            str(folder),
            "--destination",
            "center",
            "--behavior-sample",
            "--assessment",
            values["assessment"],
            "--mapping",
            values["mapping"],
            "--design",
            values["design"],
        ],
        root,
        env,
    )
    plan = json.loads(result.stdout)["plan"]
    approval = {
        name: plan[name]
        for name in ("workspace", "workspaceId", "destination", "inputs", "writeSet")
    }
    approval.update(
        version=1,
        issuer="fixture-owner",
        operation="init apply",
        planSha256=plan["sha256"],
        expiresAt=2**53 - 1,
        documents={name: values[name] for name in ("assessment", "mapping", "design")},
    )
    sign(approval)
    (folder / "plan.json").write_bytes(result.stdout.encode())
    (folder / "approval.json").write_bytes(encode(approval))
    env = {**env, "FACTORY_FIXTURE_INIT_KEY": KEY}

    def invoke(phase, expected_exit, extra=(), **variables):
        result = run(
            [
                "factory",
                "init",
                phase,
                "--plan",
                str(folder / "plan.json"),
                "--approval",
                str(folder / "approval.json"),
                "--json",
                *extra,
            ],
            folder,
            {**env, **variables},
            check=False,
        )
        assert result.returncode == expected_exit, (result.stdout, result.stderr)
        return json.loads(result.stdout)

    interrupted = invoke("apply", 5, FACTORY_FIXTURE_INIT_INTERRUPT="after-publish")
    assert interrupted["diagnostics"][0]["code"] == "init-interrupted"
    assert invoke("apply", 5)["diagnostics"][0]["code"] == "init-recovery-required"
    recovered = invoke("recover", 0, ("--run-id", plan["sha256"]))
    assert recovered["publication"]["outcome"] == "already-published"
    assert invoke("apply", 0)["publication"]["outcome"] == "already-published"
    assert_tree(folder / "center", plan)
    assert image(folder / "checkout") == before
    sample = folder / "center/behavior-sample"
    run(["git", "init", "repo"], sample, env)
    run(["git", "-C", "repo", "add", "README.md"], sample, env)
    run(
        [
            "git",
            "-C",
            "repo",
            "-c",
            "user.name=Sample",
            "-c",
            "user.email=sample@example.invalid",
            "commit",
            "-m",
            "sample",
        ],
        sample,
        env,
    )

    def scout(*args, expected=0):
        argv = ["code-scout", *args, "--workspace", ".", "--format", "json"]
        result = run(argv, sample, env, check=False)
        print(argv, "exit", result.returncode)
        assert result.returncode == expected, (result.stdout, result.stderr)
        return json.loads(result.stdout)

    scout("behavior", "compare", "--profile", "demo")
    session = scout(
        "change",
        "session",
        "begin",
        "--repo",
        "sample=repo",
        "--policy",
        "verification.toml",
        "--profile",
        "demo",
    )["session_id"]
    change = scout("change", "begin", "SAMPLE", "--session", session)["change_id"]
    passed = scout("change", "verify", change)
    assert passed["outcome"] == "VERIFIED"
    assert passed["gates"][0]["exit_code"] == 0
    candidate = sample / "outputs/price.json"
    original = candidate.read_bytes()
    candidate.write_text('{"price":101}\n')
    scout("behavior", "compare", "--profile", "demo", expected=1)
    failed = scout("change", "verify", change, expected=1)
    assert failed["outcome"] == "FAILED"
    assert failed["gates"][0]["exit_code"] == 1
    candidate.write_bytes(original)
    assert scout("change", "verify", change)["outcome"] == "VERIFIED"

    for module in ("ai_factory.skill_tools", "ai_factory.skills.skill_tools"):
        helper = run(
            [str(python), "-I", "-m", module, "validate-artifact"],
            root,
            env,
            check=False,
        )
        assert (helper.returncode, helper.stdout, helper.stderr) == (
            1,
            "",
            "Each history requires at least one revision\n",
        )


def combined_wheel(tmp_path):
    # Reconstruct a fresh checkout from the current reviewable file inventory.
    # This includes uncommitted changes, but excludes ignored local environments.
    checkout = tmp_path / "checkout"
    paths = run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        SCOUT,
    ).stdout.split("\0")
    for name in set(paths) - {""}:
        source = SCOUT / name
        if source.is_file():
            destination = checkout / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
    assert not (checkout / "members/factory").exists()
    wheel = build(checkout, tmp_path / "wheel")
    with zipfile.ZipFile(wheel) as archive:
        sources = {
            file.relative_to(checkout / "src").as_posix(): file
            for package in (
                "ai_factory", "code_scout", "review_scout", "scout_core", "scout_runner"
            )
            for file in (checkout / "src" / package).rglob("*")
            if file.is_file()
            and "assets" not in file.relative_to(checkout / "src").parts
        }
        assert set(archive.namelist()) == {
            *sources,
            *(f"ai_factory/{name}" for name in verify_assets()),
            f"ai_factory/{MANIFEST}",
            *(
                f"code_scout-0.1.0.dist-info/{name}"
                for name in ("METADATA", "WHEEL", "entry_points.txt", "RECORD")
            ),
        }
        for name, file in sources.items():
            assert archive.read(name) == file.read_bytes()
        assert (
            archive.read(f"ai_factory/{MANIFEST}")
            == (ASSET_ROOT / MANIFEST).read_bytes()
        )

    root, python, env = install(tmp_path, "combined", checkout, wheel)
    check_defaults(root, env)
    installed = inventory(root, python, env)
    assert set(installed["modules"]) == {
        "ai_factory",
        "code_scout",
        "review_scout",
        "scout_core",
        "scout_runner",
    }
    packages = installed["packages"]
    assert "ai-factory" not in packages
    assert packages["code-scout"]["entry_points"] == {
        "code-scout": "code_scout.commands.cli:app",
        "factory": "ai_factory.commands.cli:main",
        "review-scout": "review_scout.commands.cli:main",
        "scout-runner": "scout_runner.commands.cli:main",
    }
    locked = {
        row["name"]: row["version"]
        for row in tomllib.loads((checkout / "uv.lock").read_text())["package"]
    }
    assert all(locked[name] == data["version"] for name, data in packages.items())
    assert "jsonschema>=4.23" in packages["code-scout"]["requires"]
    for command in ("factory", "code-scout"):
        run([command, "--help"], root, env)
    run([str(python), "-I", "-m", "ai_factory.asset_store"], root, env)
    run(
        ["factory", "scout", "require", "--operation", "factory-story", "--json"],
        root,
        env,
    )
    setup_recovery(root, python, env)
    verification(root, env)
    return python



def check_defaults(root, env):
    state = Path(env["HOME"]) / ".evidence-scout/scout-runner"
    state.mkdir(parents=True, exist_ok=True)
    config = state / "config.toml"
    config.write_text("iterations=70\ntimeout_seconds=600")
    original = config.read_bytes(), config.stat().st_mtime_ns
    a, b = root / "first", root / "second"
    for workspace in (a, b):
        workspace.mkdir()
        (workspace / "runner.toml").write_text("""
version = 1
provider = "codex"
workers = 1
max_turns = 3

run_timeout_seconds = 5400
skills = ["runner-story"]

[verification]
policy = "verification.toml"
profile = "backend"
review = "advisory"

[repositories]
app = "."

[providers.codex]
executable = "codex"

[providers.claude]
executable = "claude"

[providers.dsh]
executable = "dsh"

[stories.US-001]
editable = ["src/pricing/", "tests/pricing/"]
providers = ["codex", "dsh", "claude"]
criteria = [["pricing-regression"], ["typecheck"]]
""")
        (workspace / "verification.toml").write_text("""
schema_version = 1
[profiles.backend.repositories.app]
[[profiles.backend.steps]]
id = "pricing-regression"
scope = "repository"
repository = "app"
argv = ["pytest"]
[[profiles.backend.steps]]
id = "typecheck"
scope = "repository"
repository = "app"
argv = ["mypy"]
""")
        (workspace / "plan.json").write_text(
            '{"name":"App","userStories":[{"id":"US-001","title":"Pricing",'
            '"description":"Check","priority":1,"passes":false,'
            '"acceptanceCriteria":["Pricing","Types"]}]}'
        )

    local = a / ".evidence-scout/scout-runner/config.toml"
    local.parent.mkdir(parents=True)
    local.write_text("iterations=20")

    def check(workspace, expected, *flags):
        result = subprocess.run(
            ["scout-runner", "plan", "plan.json", "--config", "runner.toml",
             "--json", *flags],
            cwd=workspace,
            env={**env, "OPENAI_API_KEY": "secret-canary"},
            capture_output=True,
            text=True,
        )
        assert "secret-canary" not in result.stdout + result.stderr
        assert result.returncode == 0, result.stderr
        report = json.loads(result.stdout)
        assert report["iterations"] == expected
        assert report["budgets"]["timeout_seconds"] == 600
        assert original == (config.read_bytes(), config.stat().st_mtime_ns)
        assert not list(workspace.rglob("*.sqlite*"))

    check(a, 20)
    check(b, 70)
    check(a, 10, "--iterations", "10")
    local.unlink()
    check(a, 70)
