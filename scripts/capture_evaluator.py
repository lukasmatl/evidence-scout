"""Opt-in contract probe. Keep the printed directory private."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def verify(raw, record, target):
    from ai_factory.evaluation.normalize import BASELINE

    if raw.get("incomplete_scans"):
        raise SystemExit(75)
    statuses = {row["validator"]: row["status"] for row in raw["results"]}
    checks = {
        key: statuses.get(value) in ("passed", "failed")
        for key, value in BASELINE.items()
    }
    if not all(checks.values()):
        raise SystemExit(75)
    failed = raw["overall_status"] == "failed"
    assert raw["overall_status"] in ("passed", "failed")
    assert raw["overall_passed"] is (not failed)
    assert record["exitCode"] == int(failed)
    assert record["checks"] == checks
    assert target["coverage"] == {"required": len(checks), "completed": len(checks)}
    blocked = (
        failed
        or "failed" in statuses.values()
        or any(
            str(item.get("severity")).lower() in ("critical", "high")
            for row in raw["results"]
            for item in row["findings"]
        )
    )
    assert (target["decision"] == "block") == blocked
    assert target["execution"] == "complete"
    return failed


def exercise(label, flag, value):
    workspace = root / "workspace"
    workspace.mkdir(exist_ok=True)
    factory = str(Path(sys.executable).with_name("factory"))

    def invoke(action, *args):
        key = label + action
        code = capture(
            key,
            factory,
            "equip",
            action,
            "--workspace",
            str(workspace),
            *args,
            "--json",
        )
        if code == 4:
            raise SystemExit(75)
        return code, json.loads((root / (key + ".log")).read_bytes())["evaluation"]

    code, summary = invoke("evaluate", flag, value, "--refresh")
    run = summary["runId"]
    assert invoke("report", "--run-id", run) == (0, summary)
    directory = workspace / ".evidence-scout/factory/evaluations/runs" / run
    records = json.loads((directory / "manifest.json").read_bytes())["targets"]
    targets = {t["targetId"]: t for t in summary["targets"]}
    assert len(records) == len(targets) == len(summary["targets"])
    if flag == "--pack":
        from ai_factory.equip.pack_images import resolve_pack

        expected = resolve_pack(value)
        assert expected and sorted(expected) == sorted(
            t["skillId"] for t in targets.values()
        )
    else:
        assert len(records) == 1
    for record in records:
        key = record["targetId"]
        target = targets[key]
        if not record["rawDigest"]:
            raise SystemExit(75)
        raw = json.loads((directory / "raw" / key / "report.json").read_bytes())
        failed = verify(raw, record, target)
        if label == "invalid":
            assert failed and any(
                f["check_name"] == "frontmatter_format"
                for row in raw["results"]
                for f in row["findings"]
            )
        elif label == "valid":
            assert not failed
    blocks = sum(t["decision"] == "block" for t in targets.values())
    assert code == (2 if blocks else 0)
    assert (summary["decision"] == "block") == bool(blocks)
    print(label, len(records), "targets", blocks, "blocked", code)


def main():
    global root, env
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--integration",
        action="store_true",
        help="Verify fixtures and engineering with pinned scanners (75 unavailable)",
    )
    parser.add_argument(
        "--tools", type=Path, help="Use only preinstalled integration tools in DIR"
    )
    args = parser.parse_args()
    integration = args.integration
    if args.tools and not integration:
        parser.error("--tools requires --integration")
    tools = args.tools.resolve() if args.tools else None
    root = Path(tempfile.mkdtemp(prefix="factory probe ")).resolve()
    if not tools:
        print(root, flush=True)
    env = {
        "HOME": str(root),
        "PATH": str(tools) if tools else f"{root}/.local/bin:{os.environ['PATH']}",
        "UV_NO_CONFIG": "1",
    }

    global capture

    def capture(name, *args):
        with (root / f"{name}.log").open("wb") as log:
            result = subprocess.run(
                args, cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT
            )
        (root / f"{name}.json").write_text(
            json.dumps(dict(argv=args, exit=result.returncode))
        )
        return result.returncode

    if not tools and capture(
        "install", "uv", "tool", "install", "--python", "3.13", "skillevaluator==1.5.0"
    ):
        raise SystemExit(75 if integration else "Evaluator unavailable")
    binary = str((tools or root / ".local/bin") / "skillevaluator")
    if capture("version", binary, "--version"):
        raise SystemExit(75 if integration else "Version unavailable")

    if integration:
        import shutil

        from ai_factory.evaluation.skillevaluator import ProbeError, probe

        if not tools and not shutil.which("skillspector", path=env["PATH"]):
            if capture("scanner", "uv", "tool", "install", "skillspector==2.13.7"):
                raise SystemExit(75)
        if not tools and not shutil.which("gitleaks", path=env["PATH"]):
            import platform

            system = platform.system().lower()
            arch = {"x86_64": "x64", "arm64": "arm64"}[platform.machine()]
            base = "https://github.com/gitleaks/gitleaks/releases/download"
            url = f"{base}/v8.30.0/gitleaks_8.30.0_{system}_{arch}.tar.gz"
            if capture(
                "download", "curl", "-fsSL", url, "-o", "scanner.tar.gz"
            ) or capture(
                "extract",
                "tar",
                "-xzf",
                str(root / "scanner.tar.gz"),
                "-C",
                str(root / ".local/bin"),
                "gitleaks",
            ):
                raise SystemExit(75)
        try:
            inventory = probe([], search=env["PATH"])
        except ProbeError:
            raise SystemExit(75) from None
        if dict((n, v) for n, _, v in inventory.scanners) != {
            "skillspector": "2.13.7",
            "gitleaks": "8.30.0",
        }:
            raise SystemExit(75)

    for name in ("valid", "invalid"):
        skill = root / name
        skill.mkdir()
        output = root / f"{name} reports"
        output.mkdir()
        header = (
            "---\nname: valid\n"
            "description: Count words when asked for a word count.\n---\n"
        )
        body = (
            "# Word count\n\n"
            "Split the supplied text on whitespace and return the token count.\n"
        )
        (skill / "SKILL.md").write_text((header if name == "valid" else "") + body)
        if integration:
            exercise(name, "--path", str(skill))
            continue
        capture(
            name,
            binary,
            "validate",
            str(skill),
            "--tiers",
            "1",
            "--no-llm",
            "--report",
            "json",
            "--output-dir",
            str(output),
        )
    if integration:
        exercise("engineering", "--pack", "engineering")


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.TimeoutExpired):
        raise SystemExit(75) from None
