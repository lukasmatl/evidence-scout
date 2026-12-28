"""Installed Scout qualification across a disposable verification center."""

import hashlib
import importlib.util
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from code_scout.verification.behavior import load_behavior

from .test_behavior_browser import HTML, WORKFLOW
from .test_behavior_gate import FIXTURE
from .test_behavior_http import REQUEST
from .test_behavior_http import endpoint as http_endpoint

endpoint = http_endpoint


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def setup_center(tmp_path, monkeypatch):
    center = tmp_path / "center"
    subprocess.run(["sh", str(FIXTURE / "bootstrap.sh"), str(center)], check=True)
    guard = tmp_path / "bin"
    guard.mkdir()
    factory = guard / "factory"
    factory.write_text(
        f"#!/bin/sh\ntouch {shlex.quote(str(tmp_path / 'factory-called'))}\nexit 99\n"
    )
    factory.chmod(0o755)
    monkeypatch.setenv(
        "PATH", f"{guard}:{Path(sys.executable).parent}:{os.environ['PATH']}"
    )
    return center


def shell(center, *args, expected=0, error=None):
    command = shlex.join(
        ["code-scout", *args, "--workspace", str(center), "--format", "json"]
    )
    result = subprocess.run(
        ["sh", "-c", command], cwd=center, capture_output=True, text=True, timeout=90
    )
    print(f"{command} -> {result.returncode}")
    assert result.returncode == expected, (result.stdout, result.stderr)
    if error:
        assert error in result.stderr
        return None
    return json.loads(result.stdout)


def admit(center, policy):
    session = shell(
        center,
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
        policy,
        "--profile",
        "demo",
    )["session_id"]
    change = shell(center, "change", "begin", "US-018", "--session", session)[
        "change_id"
    ]
    for member in ("api", "client"):
        state = center / member / "src/state.txt"
        state.write_text(state.read_text() + "contract=ready\n")
    return change


def ordinary(center):
    change = admit(center, "verification.toml")
    run = shell(center, "change", "verify", change)
    assert [(gate["id"], gate["exit_code"]) for gate in run["gates"]] == [
        ("api-check", 0),
        ("client-check", 0),
        ("cross-repository-contract", 0),
    ]
    assert shell(center, "change", "finish", change, "--run", run["run_id"])["receipt"]


def test_base_only(tmp_path, monkeypatch):
    assert importlib.util.find_spec("playwright") is None
    ordinary(setup_center(tmp_path, monkeypatch))
    assert not (tmp_path / "factory-called").exists()


def test_optional_center(tmp_path, monkeypatch, endpoint):  # noqa: F811
    browser_python = os.environ.get("SCOUT_BROWSER_PYTHON")
    if not browser_python:
        pytest.skip("Set SCOUT_BROWSER_PYTHON to the separate browser environment")
    server, origin = endpoint
    center = setup_center(tmp_path, monkeypatch)
    reviewed, outputs = center / "reviewed", center / "outputs"
    fixtures = {
        "http": REQUEST,
        "sqlite": (
            b'{"seed":[{"id":1,"value":"old"}],"action":{"operation":"delete","id":1}}'
        ),
        "browser": WORKFLOW,
    }
    for key, raw in fixtures.items():
        (reviewed / f"{key}.json").write_bytes(raw)
    (reviewed / "page.html").write_bytes(HTML)
    mode = outputs / "mode"
    mode.write_text("commit")
    observer = reviewed / "observer.py"
    observer.write_text(f"""import hashlib, json, os, subprocess
from pathlib import Path
from code_scout.verification.behavior.http import observe_http
from code_scout.verification.behavior.sqlite import observe_sqlite

def fixture(key):
    return Path(f"reviewed/{{key}}.json").read_bytes()

http = observe_http(origin={origin!r}, fixture=fixture("http"),
                     expected_status=200, response_fields=("items",), timeout=10)
sqlite = observe_sqlite(fixture=fixture("sqlite"),
                        target_mode=Path("outputs/mode").read_text())
browser = subprocess.check_output(
    [{browser_python!r}, "-c",
     "from pathlib import Path; import sys; "
     "from code_scout.verification.behavior.browser import observe_browser; "
     "sys.stdout.buffer.write(observe_browser("
     "workflow=Path('reviewed/browser.json').read_bytes(), "
     "html=Path('reviewed/page.html').read_bytes()))"],
    env={{**os.environ, "PLAYWRIGHT_BROWSERS_PATH": "0"}}, timeout=25,
)
print(json.dumps({{"observations": [
    {{"scenario_id": key, "fixture_sha256": hashlib.sha256(fixture(key)).hexdigest(),
      "health": {{key: healthy}}, "document": document.decode()}}
    for key, document, healthy in [
        ("http", http.document, http.status_matches),
        ("sqlite", sqlite.document, True),
        ("browser", browser, True),
    ]
]}}))
""")
    profile = center / "behavior.toml"
    profile.write_text(
        profile.read_text().split("[baseline]")[0]
        + "".join(
            f'[[scenarios]]\nid = "{key}"\nkind = "file-json"\n'
            f'fixture_path = "reviewed/{key}.json"\n'
            f'candidate_path = "outputs/{key}.json"\n'
            f'[[scenarios.assertions]]\nid = "{key}"\nrule = "exact-json"\n'
            for key in fixtures
        )
    )
    policy = center / "behavior-verification.toml"
    raw_policy = (
        policy.read_text()
        .replace(
            '"outputs/price.json"',
            '"outputs/http.json", "outputs/sqlite.json", '
            '"outputs/browser.json", "outputs/mode"',
        )
        .replace(
            '"reviewed/request.json"',
            '"reviewed/http.json", "reviewed/sqlite.json", '
            '"reviewed/browser.json", "reviewed/page.html"',
        )
    )
    policy.write_text(raw_policy)

    def precollect():
        result = subprocess.run(
            [sys.executable, str(observer)],
            cwd=center,
            capture_output=True,
            timeout=45,
        )
        assert result.returncode == 0, result.stderr.decode(errors="replace")
        observations = json.loads(result.stdout)["observations"]
        for item in observations:
            (outputs / f"{item['scenario_id']}.json").write_text(item["document"])
        return observations

    observations = precollect()
    assert json.loads(observations[1]["document"])["passed"]
    manifest = tmp_path / "capture.json"
    manifest.write_text(
        json.dumps(
            {
                "source_revision": subprocess.check_output(
                    ["git", "-C", str(center / "schemas"), "rev-parse", "HEAD"],
                    text=True,
                ).strip(),
                "source_content_sha256": sha(b"".join([*fixtures.values(), HTML])),
                "observer_sha256": sha(observer.read_bytes()),
                "scenario_digest": load_behavior(
                    center, profile="demo"
                ).definition_digest,
                "observations": observations,
            }
        )
    )
    reference = reviewed / "baseline.json"
    previous = reference.read_bytes()
    proposal = shell(
        center,
        "behavior",
        "capture",
        "--profile",
        "demo",
        "--manifest",
        str(manifest),
        "--output",
        str(tmp_path / "proposals"),
    )
    assert set(proposal["coverage"]) == set(fixtures)
    assert reference.read_bytes() == previous
    approved = Path(proposal["path"]).read_bytes()
    assert sha(approved) == proposal["sha256"]
    reference.write_bytes(approved)
    with profile.open("a") as stream:
        stream.write(
            '\n[baseline]\npath = "reviewed/baseline.json"\n'
            f'sha256 = "{sha(approved)}"\n'
        )

    change = admit(center, policy.name)

    def verify(expected):
        run = shell(center, "change", "verify", change, expected=expected)
        assert [gate["exit_code"] for gate in run["gates"]] == [0, 0, 0, expected]
        return run

    def refuse(run, error):
        shell(
            center,
            "change",
            "finish",
            change,
            "--run",
            run["run_id"],
            expected=1,
            error=error,
        )

    server.response = (200, b"malformed")
    unavailable = verify(2)
    assert unavailable["gates"][-1]["behavior_report"] is None
    refuse(unavailable, "not a verified task run")
    server.response = (200, b'{"items":[1,2]}')
    mode.write_text("rollback")
    precollect()
    failed = verify(1)
    refuse(failed, "not a verified task run")
    artifact = failed["gates"][-1]["behavior_report"]
    retained = (
        center
        / ".evidence-scout/code-scout/verification/runs"
        / failed["run_id"]
        / artifact["name"]
    )
    assert sha(retained.read_bytes()) == artifact["sha256"]

    mode.write_text("commit")
    precollect()
    run = verify(0)
    schema = center / "schemas/contract.txt"
    original = schema.read_bytes()
    schema.write_bytes(original + b"\ndrift")
    refuse(run, "no longer matches")
    schema.write_bytes(original)
    mode.write_text("rollback")
    refuse(run, "no longer matches")
    mode.write_text("commit")
    shell(center, "change", "finish", change, "--run", run["run_id"])

    # Apply the reviewed ordinary policy in a fresh session and remove observers.
    profile.unlink()
    policy.unlink()
    observer.unlink()
    calls = server.calls
    ordinary(center)
    assert server.calls == calls
    diff = shell(center, "behavior", "diff", "--run", failed["run_id"])
    report = diff["behavior_reports"][0]
    assert not report["passed"]
    assert {item["scenario_id"] for item in report["observations"]} == set(fixtures)
    assert not (tmp_path / "factory-called").exists()
