import base64
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from ai_factory.planning.assessment import assess
from ai_factory.utils.scope import path_binding

BASELINE = Path(__file__).parents[1] / "fixtures" / "baseline"


def snapshot(root):
    return {
        str(path.relative_to(root)): (
            stat.S_IMODE(path.lstat().st_mode),
            os.readlink(path)
            if path.is_symlink()
            else path.read_bytes()
            if path.is_file()
            else None,
            path.lstat().st_mtime_ns,
        )
        for path in root.rglob("*")
    }


def run(root, *args, path=""):
    before = snapshot(root)
    result = subprocess.run(
        [str(Path(sys.executable).with_name("factory")), "--json", "assess", *args],
        cwd=root,
        env={**os.environ, "PATH": path},
        capture_output=True,
        text=True,
    )
    assert snapshot(root) == before
    assert result.stderr == ""
    report = json.loads(result.stdout)
    assert report["exitCode"] == result.returncode
    assert report["writeSet"] == []
    return report


def repo(root, name):
    path = root / name
    (path / ".git").mkdir(parents=True)
    return path


def test_baseline(tmp_path):
    root = tmp_path.resolve()
    checkout = repo(root, "checkout")
    images = json.loads((BASELINE / "images.json").read_text())["repository-before"]
    for name, image in images.items():
        path = checkout / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(base64.b64decode(image["bytes"]))
        path.chmod(image["mode"])
    expected = json.loads(
        json.loads((BASELINE / "raw.json").read_text())["assess"]["stdout"]
    )
    actual = run(root, "--workspace", ".", "--repo", "checkout")
    expected["assessment"]["repositories"][0]["scope"] = {
        "pathBinding": path_binding(checkout),
        "directory": [checkout.stat().st_dev, checkout.stat().st_ino],
        "exclusions": [],
    }
    assert actual == expected


def test_multi_repository(tmp_path):
    root = tmp_path.resolve()
    web, api, sibling = (repo(root, name) for name in ("web", "api", "off-scope"))
    (web / "package.json").write_text('{"scripts":{"test":"touch sentinel"}}')
    (web / "scripts").mkdir()
    (web / "scripts/test.sh").write_text("touch sentinel")
    (web / "tests").mkdir()
    (web / "tests/api.test.ts").write_text("\nexpect(res.status).toBe(200)")
    (web / "README.md").write_text("excluded")
    (api / "global.json").write_text("{}")
    (api / "sample.csproj").write_text("<Project />")
    (sibling / "package.json").write_text("{ invalid")
    result = run(
        root,
        "--workspace",
        ".",
        "--repo",
        "web",
        "--repo",
        "api",
        "--exclude",
        "web/README.md",
        "--exclude",
        "off-scope",
    )
    assert result["exitCode"] == 1
    assert [d["code"] for d in result["diagnostics"]] == ["scout-coverage-unavailable"]
    first, second = result["assessment"]["repositories"]
    assert first["scope"]["exclusions"] == ["README.md"]
    assert [f["code"] for f in first["findings"]] == [
        "test-script-declared",
        "package-manifest",
        "api-assertion",
        "script-source",
        "git-state-unknown",
    ]
    assert [f["code"] for f in second["findings"]] == [
        "first-check-unresolved",
        "dotnet-project",
        "dotnet-sdk-config",
        "git-state-unknown",
    ]
    assert all(
        r["execution"] == "disabled" and r["verification"] == "unverified"
        for r in (first, second)
    )


def test_empty_and_ambiguous(tmp_path):
    root = tmp_path.resolve()
    repo(root, "web")
    assert run(root, "--workspace", ".")["exitCode"] == 3
    assert run(root, "--workspace", ".", "--repo=")["exitCode"] == 0


def test_link_and_nested_scope(tmp_path):
    root = tmp_path.resolve()
    web = repo(root, "web")
    nested = repo(web, ".github")
    (nested / "workflows").mkdir()
    (nested / "workflows/ci.yml").write_text("jobs: {}")
    (nested / "package.json").write_text('{"scripts":{"test":"touch sentinel"}}')
    (web / "package.json").symlink_to(nested / "package.json")
    result = run(root, "--repo", "web")
    assert result["exitCode"] == 3
    assert [d["code"] for d in result["diagnostics"]] == [
        "inspection-incomplete",
        "scout-coverage-unavailable",
    ]
    assert [f["code"] for f in result["assessment"]["repositories"][0]["findings"]] == [
        "first-check-unresolved",
        "unreadable-signal",
        "git-state-unknown",
    ]


@pytest.mark.parametrize(
    "freshness,expected", [("fresh", "available"), ("stale", "unavailable")]
)
def test_scout_status_only(tmp_path, monkeypatch, freshness, expected):
    root = repo(tmp_path.resolve(), "web")
    report = {
        "schema_version": "1",
        "index": {"state": "ready"},
        "freshness": {"state": freshness},
        "coverage": {
            "scan_scope": {"state": "full"},
            "file_discovery": {"file_count": 4},
        },
    }
    calls = []

    def status(args, **kwargs):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, json.dumps(report).encode())

    monkeypatch.setattr("ai_factory.planning.assessment.run_tool", status)
    before = snapshot(root)
    diagnostics, result = assess({"workspace": str(root)})
    assert snapshot(root) == before
    assert calls == [
        ["code-scout", "status", "--workspace", str(root), "--format", "json"]
    ]
    assert result["scoutCoverage"] == expected
    assert bool(diagnostics) == (expected == "unavailable")


def test_multi_baseline(tmp_path):
    root = tmp_path.resolve()
    images = json.loads((BASELINE / "images.json").read_text())
    assert images["assessment-multi-before"] == images["assessment-multi-after"]
    for name in ("checkout", "api", "off-scope"):
        repo(root, name)
    for name, image in images["assessment-multi-before"].items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(base64.b64decode(image["bytes"]))
        path.chmod(image["mode"])
    fixture = json.loads((BASELINE / "raw.json").read_text())["assess-multi"]
    expected = json.loads(fixture["stdout"])
    actual = run(root, *fixture["argv"][2:])
    for name, report in zip(
        ("checkout", "api"), expected["assessment"]["repositories"], strict=True
    ):
        checkout = root / name
        report["scope"]["pathBinding"] = path_binding(checkout)
        report["scope"]["directory"] = [checkout.stat().st_dev, checkout.stat().st_ino]
    assert actual == expected


def test_unknown_and_owner_preferences(tmp_path):
    root = repo(tmp_path.resolve(), "checkout")

    def signals():
        report = run(root, "--workspace", ".")
        return {s["id"]: s for s in report["assessment"]["repositories"][0]["signals"]}

    missing = signals()
    assert missing["test-script-declared"]["state"] == "unknown"
    assert missing["test-script-declared"]["evidence"] == []
    assert "owner.preferences.allowExternalSkills" not in missing
    (root / ".factory").mkdir()
    (root / ".factory/intent.json").write_text(
        '{"version":1,"preferences":{"allowExternalSkills":false,"reuseGlobalSkills":true}}'
    )
    current = signals()
    assert current["owner.preferences.allowExternalSkills"]["value"] is False
    assert current["owner.preferences.reuseGlobalSkills"]["value"] is True
    assert current["ci-definition"] == missing["ci-definition"]


def test_explicit_empty_script(tmp_path):
    root = repo(tmp_path.resolve(), "checkout")
    (root / "package.json").write_text('{"scripts":{"test":""}}')
    report = run(root, "--workspace", ".")
    signals = report["assessment"]["repositories"][0]["signals"]
    test = next(s for s in signals if s["id"] == "test-script-declared")
    assert test["state"] == "absent"
    assert test["evidence"][0]["selector"] == "test-script-empty"


def test_large_npm_lock(tmp_path):
    root = tmp_path.resolve()
    checkout = repo(root, "checkout")
    lock = checkout / "package-lock.json"
    lock.write_text('{"lockfileVersion":3}' + " " * 474100)
    report = run(root, "--workspace", ".", "--repo", "checkout")
    assert "unreadable-signal" not in json.dumps(report)
    assert "package-lock.json" in json.dumps(report)
