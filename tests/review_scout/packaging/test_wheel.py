import json
import os
import subprocess
import sys

from ..runtime.test_baseline import HERE, stage_case
from ..runtime.test_baseline import repo as repo


def test_wheel(repo, tmp_path):
    root, git, run = repo
    out = tmp_path / "dist"
    bin_dir = tmp_path / "env/bin"
    python = bin_dir / "python"
    env = dict(os.environ, UV_OFFLINE="1")
    env.pop("PYTHONPATH", None)

    def uv(*args):
        subprocess.run(["uv", *args], cwd=HERE.parents[1], env=env, check=True)

    uv("build", "--wheel", "--offline", "--out-dir", out)
    (wheel,) = out.glob("*.whl")
    uv("venv", "--python", sys.executable, bin_dir.parent)
    uv("pip", "install", "--offline", "--python", python, wheel)
    for name, args in [
        ("factory", "equip catalog --json"),
        ("code-scout", "status --format json"),
    ]:
        script = bin_dir / name
        assert dict(
            help=run(script, "--help"), response=json.loads(run(script, *args.split()))
        ) == json.loads((HERE / f"{name}.json").read_text())
    stage_case(repo, "T2")
    cli = bin_dir / "review-scout"
    assert "plan" in run(cli, "--help")

    def check(code, *args):
        result = subprocess.run(
            [cli, *args, "--format", "json"],
            cwd=root,
            env=dict(
                PATH=os.environ["PATH"],
                HOME=str(tmp_path / "home"),
                PYTHONDONTWRITEBYTECODE="1",
            ),
            capture_output=True,
            text=True,
        )
        assert result.returncode == code, (result.stdout, result.stderr)
        if code == 2:
            assert result.stderr
            return
        data = json.loads(result.stdout)
        run(
            python,
            "-I",
            "-c",
            "from review_scout.commands.contracts import validate; "
            "import json,sys; validate(sys.argv[1],json.loads(sys.argv[2]))",
            data["schema"],
            result.stdout,
        )
        return data

    plan = check(0, "plan", "--staged")
    context = check(1, "context", "--staged", "--bundle", plan["bundles"][0]["id"])
    assert context["evidence"]
    report = check(0, "review", "--staged")
    ref = next(e for e in report["evidence"] if e["native"].get("side") == "new")
    citation = dict(
        id=ref["id"],
        repo="workspace",
        path="pricing.ts",
        side="new",
        start=1,
        end=1,
        quote=git("show", ":pricing.ts"),
    )
    claim = dict(
        id="price",
        behavior="lower price",
        trigger="45 minutes",
        consequence="undercharge",
        next="compare baseline",
        refs=[citation],
    )
    path = root / "claims.json"
    path.write_text(
        json.dumps(
            dict(schema="review-claims/1", scope=plan["scope"]["id"], claims=[claim])
        )
    )
    assert (
        check(0, "review", "--staged", "--claims", path)["findings"][0]["kind"]
        == "lead"
    )
    check(2, "plan")
    assert check(1, "review", "--base", "missing")["status"] == "incomplete"
