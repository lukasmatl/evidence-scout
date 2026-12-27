"""Offline screenshot and layout controls with real Chromium."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from .test_behavior_browser import WORKFLOW
from .test_behavior_gate import FIXTURE, cli


def test_visual_browser_controls(tmp_path, monkeypatch):
    python = os.environ.get("SCOUT_BROWSER_PYTHON")
    if not python:
        pytest.skip("Set SCOUT_BROWSER_PYTHON to the separate browser environment")
    workflow = tmp_path / "workflow.json"
    workflow.write_bytes(WORKFLOW)
    page = tmp_path / "fixture.html"
    original = """<!doctype html><style>
    #price {position:absolute; left:10px; top:10px; width:100px; height:30px}
    #buy {position:absolute; left:10px; top:60px}
    #dot {position:absolute; left:10px; top:120px; width:1px; height:1px}
    </style><output id="price">Pending</output><i id="dot"></i>
    <button id="buy" onclick="document.querySelector('#price').textContent='125';
    document.querySelector('#price').style.left='10px';
    document.querySelector('#dot').style.background='black'">Confirm</button>"""
    page.write_text(original)
    reviewed = tmp_path / "baseline" / "reviewed.json"
    config = {}

    def pin():
        reviewed.write_text(json.dumps(config))
        return hashlib.sha256(reviewed.read_bytes()).hexdigest()

    def run(name, expected, digest=None):
        output = tmp_path / name
        argv = [
            python,
            "-m",
            "code_scout.verification.behavior.visual",
            "--workflow",
            str(workflow),
            "--html",
            str(page),
            "--output",
            str(output),
        ]
        if digest:
            argv += ["--reviewed", str(reviewed), "--reviewed-sha256", digest]
        command = subprocess.run(
            argv,
            env={**os.environ, "PLAYWRIGHT_BROWSERS_PATH": "0"},
            capture_output=True,
            text=True,
            timeout=30,
        )
        print(f"{argv!r} -> {command.returncode}: {command.stdout}{command.stderr}")
        assert command.returncode == expected
        if expected == 2:
            assert not (output / "report.json").exists()
            return None
        report = json.loads((output / "report.json").read_text())
        for check in report["checkpoints"].values():
            for kind in ("image", "baseline", "diff") if digest else ("image",):
                artifact = check[kind]
                raw = (output / artifact["name"]).read_bytes()
                assert raw.startswith(b"\x89PNG")
                assert hashlib.sha256(raw).hexdigest() == artifact["sha256"]
        return report

    config.update(
        metric="changed-pixel-ppm",
        max_changed_ppm=1,
        max_layout_px=0,
        masks={"initial": [[0, 0, 40, 24]], "confirmed": [[0, 0, 40, 24]]},
        baseline=run("baseline", 0),
    )
    # Leave exactly 1,000,000 pixels unmasked, so one pixel is exactly one ppm.
    config["masks"] = {name: [[0, 200, 120, 200]] for name in config["masks"]}
    digest = pin()
    assert run("exact", 0, digest)["passed"]
    page.write_text(original.replace("background='black'", "background='red'"))
    assert run("boundary", 0, digest)["checkpoints"]["confirmed"]["changed_pixels"] == 1

    page.write_text(original.replace("left='10px'", "left='11px'"))
    cases = run("layout-shift", 1, digest)["checkpoints"]
    assert cases["initial"]["passed"]
    assert cases["confirmed"]["max_layout_delta_px"] == 1
    assert not cases["confirmed"]["passed"]

    page.write_text(original)
    image = reviewed.parent / "confirmed.png"
    saved = image.read_bytes()
    image.unlink()
    run("missing-image", 2, digest)
    image.write_bytes(saved)
    config["max_changed_ppm"] = 100
    pin()
    run("changed-admitted-threshold", 2, digest)

    config["max_changed_ppm"] = 1
    assert pin() == digest
    workspace = tmp_path / "workspace"
    subprocess.run(["sh", str(FIXTURE / "bootstrap.sh"), str(workspace)], check=True)
    monkeypatch.setenv("PATH", f"{Path(sys.executable).parent}:{os.environ['PATH']}")
    shutil.copytree(reviewed.parent, workspace / "reviewed/visual")
    shutil.copy(workflow, workspace / "reviewed/visual/workflow.json")
    candidate = workspace / "outputs/fixture.html"
    candidate.write_text(original)
    worker = workspace / "reviewed/visual/verify.py"
    worker.write_text(f"""import os, subprocess, sys, tempfile
from pathlib import Path

parent = tempfile.mkdtemp(dir={str(tmp_path)!r})
result = subprocess.run(
        [{python!r}, "-m", "code_scout.verification.behavior.visual",
         "--workflow", "reviewed/visual/workflow.json",
         "--html", "outputs/fixture.html",
         "--output", str(Path(parent) / "visual"),
         "--reviewed", "reviewed/visual/reviewed.json",
         "--reviewed-sha256", {digest!r}],
        env={{**os.environ, "PLAYWRIGHT_BROWSERS_PATH": "0"}}, timeout=25,
 )
sys.exit(result.returncode)
""")
    policy = workspace / "behavior-verification.toml"
    content = policy.read_text().split(
        '[[profiles.demo.steps]]\nid = "behavior-compare"'
    )[0]
    content = content.replace(
        '"outputs/price.json"]', '"outputs/price.json", "outputs/fixture.html"]'
    ).replace(
        '"reviewed/request.json"]', '"reviewed/request.json", "reviewed/visual/**"]'
    )
    policy.write_text(
        content
        + """
[[profiles.demo.steps]]
id = "visual-compare"
scope = "workspace"
repositories = ["api", "client", "schemas"]
argv = ["python3", "reviewed/visual/verify.py"]
"""
    )
    session = cli(
        workspace,
        "change",
        "session",
        "begin",
        "--repo",
        "api=api",
        "--repo",
        "client=client",
        "--reference-repo",
        "schemas=schemas",
        "--policy",
        policy.name,
        "--profile",
        "demo",
    )["session_id"]
    change = cli(workspace, "change", "begin", "US-017", "--session", session)[
        "change_id"
    ]
    for member in ("api", "client"):
        state = workspace / member / "src/state.txt"
        state.write_text(state.read_text() + "contract=ready\n")
    for html, expected in [
        (original, 0),
        (original.replace("left='10px'", "left='11px'"), 1),
    ]:
        candidate.write_text(html)
        report = cli(workspace, "change", "verify", change, expected=expected)
        assert [gate["exit_code"] for gate in report["gates"]] == [0, 0, 0, expected]
    config["max_changed_ppm"] = 100
    (workspace / "reviewed/visual/reviewed.json").write_text(json.dumps(config))
    report = cli(workspace, "change", "verify", change, expected=1)
    assert report["gates"][-1]["exit_code"] == 2
