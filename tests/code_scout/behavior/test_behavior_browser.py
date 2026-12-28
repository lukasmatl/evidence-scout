"""Offline browser controls with a separate optional Playwright installation."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from code_scout.verification.behavior import load_behavior
from code_scout.verification.behavior.browser import observe_browser
from code_scout.verification.behavior.comparison import InvalidObservation

from .test_behavior_gate import FIXTURE, cli

WORKFLOW = json.dumps(
    [
        {"id": "initial", "click": None, "wait_ms": 0, "selectors": ["#price", "#buy"]},
        {
            "id": "confirmed",
            "click": "#buy",
            "wait_ms": 0,
            "selectors": ["#price", "#buy"],
        },
    ]
).encode()
HTML = b"""<!doctype html><output id="price">Pending</output>
<button id="buy" onclick="document.querySelector('#price').textContent='125';
this.disabled=true">Confirm</button>"""


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


@pytest.mark.parametrize("raw", [b"[]", b"[{}]", b'{"checkpoints":[]}'])
def test_empty_or_invalid_coverage(raw):
    with pytest.raises(InvalidObservation):
        observe_browser(workflow=raw, html=HTML)


@pytest.mark.parametrize("installed", [False, True], ids=["base", "chromium"])
def test_required_browser_gate(tmp_path, monkeypatch, installed):
    python = os.environ.get("SCOUT_BROWSER_PYTHON") if installed else sys.executable
    if not python:
        pytest.skip("Set SCOUT_BROWSER_PYTHON to the separate browser environment")
    workspace = tmp_path / "workspace"
    subprocess.run(["sh", str(FIXTURE / "bootstrap.sh"), str(workspace)], check=True)
    monkeypatch.setenv("PATH", f"{Path(sys.executable).parent}:{os.environ['PATH']}")
    (workspace / "reviewed/request.json").write_bytes(WORKFLOW)
    (workspace / "reviewed/fixture.html").write_bytes(HTML)
    page = workspace / "outputs/fixture.html"
    candidate = workspace / "outputs/price.json"
    worker = workspace / "reviewed/browser-worker.py"
    worker.write_text("""import sys
from pathlib import Path
from code_scout.verification.behavior.browser import observe_browser
from code_scout.verification.behavior.comparison import InvalidObservation
try:
    sys.stdout.buffer.write(observe_browser(
        workflow=Path('reviewed/request.json').read_bytes(),
        html=Path(sys.argv[1]).read_bytes(),
    ))
except InvalidObservation as error:
    sys.exit(str(error))
""")
    # The base environment must have no Playwright. The optional worker uses
    # its own pinned interpreter and package-local Chromium installation.
    if not installed:
        subprocess.run(
            [
                python,
                "-c",
                "import importlib.util; "
                "assert importlib.util.find_spec('playwright') is None",
            ],
            check=True,
        )
    script = workspace / "reviewed/observer.py"
    script.write_text(f"""import hashlib, json, os, subprocess
from pathlib import Path
raw = subprocess.check_output(
    [{python!r}, 'reviewed/browser-worker.py', 'outputs/fixture.html'],
    env={{**os.environ, 'PLAYWRIGHT_BROWSERS_PATH': '0'}}, timeout=25,
)
fixture = Path("reviewed/request.json").read_bytes()

print(json.dumps({{'observations': [{{'scenario_id': 'price',
    'fixture_sha256': hashlib.sha256(fixture).hexdigest(),
    'health': {{'price-document': True}}, 'document': raw.decode()}}]}}))
""")
    policy = workspace / "behavior-verification.toml"
    policy.write_text(
        policy.read_text()
        .replace(
            '"outputs/price.json"]', '"outputs/price.json", "outputs/fixture.html"]'
        )
        .replace(
            '"reviewed/request.json"]',
            '"reviewed/request.json", "reviewed/fixture.html", '
            '"reviewed/browser-worker.py"]',
        )
    )

    def collect(path, expected=0):
        argv = [python, str(worker), str(path)]
        result = subprocess.run(
            argv,
            cwd=workspace,
            capture_output=True,
            timeout=25,
            env={**os.environ, "PLAYWRIGHT_BROWSERS_PATH": "0"},
        )
        print(f"{argv!r} -> {result.returncode} {result.stderr.decode().strip()}")
        assert result.returncode == expected
        return result.stdout

    page.write_bytes(HTML)
    if installed:
        healthy = collect(workspace / "reviewed/fixture.html")
        assert collect(page) == healthy
        checkpoints = json.loads(healthy)["checkpoints"]
        assert [item["id"] for item in checkpoints] == ["initial", "confirmed"]
        assert checkpoints[-1]["action_succeeded"] is True
        assert checkpoints[-1]["dom"]["#buy"][0]["disabled"] is True
        assert checkpoints[-1]["dom"]["#price"][0]["text"] == "125"
    else:
        collect(page, expected=1)
        # A reviewed baseline exists even on a host missing the collector.
        healthy = b'{"checkpoints":[{"id":"previously-reviewed"}]}'
    candidate.write_bytes(healthy)
    definition = load_behavior(workspace, profile="demo")
    manifest = tmp_path / "capture.json"
    manifest.write_text(
        json.dumps(
            {
                "source_revision": "a" * 40,
                "source_content_sha256": digest(HTML),
                "observer_sha256": digest(script.read_bytes()),
                "scenario_digest": definition.definition_digest,
                "observations": [
                    {
                        "scenario_id": "price",
                        "document": healthy.decode(),
                        "fixture_sha256": digest(WORKFLOW),
                        "health": {"price-document": True},
                    }
                ],
            }
        )
    )
    proposal = cli(
        workspace,
        "behavior",
        "capture",
        "--profile",
        "demo",
        "--manifest",
        str(manifest),
        "--output",
        str(tmp_path / "proposals"),
    )
    baseline = workspace / "reviewed/baseline.json"
    old_hash = digest(baseline.read_bytes())
    baseline.write_bytes(Path(proposal["path"]).read_bytes())
    behavior = workspace / "behavior.toml"
    behavior.write_text(behavior.read_text().replace(old_hash, proposal["sha256"]))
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
        "behavior-verification.toml",
        "--profile",
        "demo",
    )["session_id"]
    change = cli(workspace, "change", "begin", "US-016", "--session", session)[
        "change_id"
    ]
    for member in ("api", "client"):
        state = workspace / member / "src/state.txt"
        state.write_text(state.read_text() + "contract=ready\n")
    cases = [(HTML, 2)]
    if installed:
        cases = [
            (HTML, 0),
            (HTML.replace(b"125", b"126"), 1),
            (HTML.replace(b"this.disabled=true", b"this.disabled=false"), 1),
            (
                HTML.replace(
                    b"this.disabled=true", b"location='http://blocked.invalid/'"
                ),
                2,
            ),
        ]
    for html, expected in cases:
        page.write_bytes(html)
        if expected != 2:
            candidate.write_bytes(collect(page))
        elif installed:
            collect(page, expected=1)
        cli(workspace, "behavior", "compare", "--profile", "demo", expected=expected)
        run = cli(workspace, "change", "verify", change, expected=expected)
        assert [gate["exit_code"] for gate in run["gates"]] == [0, 0, 0, expected]
        gate = run["gates"][-1]
        assert gate["evidence_complete"] is (expected != 2)
        if expected == 2:
            assert gate["behavior_report"] is None
            continue
        diff = cli(workspace, "behavior", "diff", "--run", run["run_id"])
        report = diff["behavior_reports"][0]
        assert report["passed"] is (expected == 0)
        observation = report["observations"][0]
        assert observation["actual"]["sha256"] == digest(candidate.read_bytes())
        artifact = gate["behavior_report"]
        artifact_file = (
            workspace
            / ".evidence-scout/code-scout/verification/runs"
            / run["run_id"]
            / artifact["name"]
        )
        assert digest(artifact_file.read_bytes()) == artifact["sha256"]


def test_launch_failure_is_sanitized(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from code_scout.verification.behavior import browser

    driver = MagicMock()
    chromium = driver.return_value.__enter__.return_value.chromium
    chromium.launch.side_effect = OSError("private fixture path")
    monkeypatch.setattr(browser, "version", lambda _: browser.PLAYWRIGHT_VERSION)
    monkeypatch.setitem(
        __import__("sys").modules,
        "playwright.sync_api",
        SimpleNamespace(Error=OSError, sync_playwright=driver),
    )
    with pytest.raises(InvalidObservation) as caught:
        observe_browser(workflow=WORKFLOW, html=HTML)
    assert str(caught.value) == (
        "browser observation: Browser collection unavailable during Chromium launch"
    )
    chromium.launch.assert_called_once()
