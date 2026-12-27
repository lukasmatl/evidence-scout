"""Offline HTTP observer and native behavior lifecycle controls."""

import hashlib
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from code_scout.verification.behavior import load_behavior
from code_scout.verification.behavior.http import HTTPUnavailable, observe_http

from .test_behavior_gate import FIXTURE, cli

REQUEST = b'{"method":"GET","route":"/items"}'


@pytest.fixture
def endpoint():
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            server = self.server
            server.calls += 1
            server.authorization = self.headers.get("Authorization")
            status, body = server.response
            if server.delay:
                time.sleep(server.delay)
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Location", "/never-follow")
            self.end_headers()
            try:
                self.wfile.write(body)
            except OSError:
                pass

        def do_POST(self):
            self.server.mutations += 1
            self.do_GET()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.response = (200, b'{"items":[1,2],"ignored":"Bearer private-token"}')
    server.delay = server.calls = server.mutations = 0
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server, f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def collect(origin, **kwargs):
    return observe_http(
        origin=origin,
        fixture=REQUEST,
        expected_status=200,
        response_fields=("items",),
        **kwargs,
    )


def test_http_limits_and_disposable_mutation(endpoint):
    server, origin = endpoint
    result = collect(origin, authorization="Bearer private-token")
    assert result.status_matches
    assert json.loads(result.document) == {
        "method": "GET",
        "request_sha256": hashlib.sha256(REQUEST).hexdigest(),
        "status": 200,
        "body": {"items": [1, 2]},
    }
    assert b"private-token" not in result.document
    assert server.authorization == "Bearer private-token"
    server.response = 200, b'{"items":["private-token"]}'
    with pytest.raises(HTTPUnavailable):
        collect(origin, authorization="Bearer private-token")
    for status, body in [
        (302, b'{"items":[]}'),
        (200, b"broken"),
        (200, b'{"items":[]}'),
    ]:
        server.response = status, body
        before = server.calls
        with pytest.raises(HTTPUnavailable):
            collect(
                origin,
                max_response_bytes=5 if status == 200 and body != b"broken" else 1024,
            )
        assert server.calls == before + 1
    server.response = 200, b'{"items":[]}'
    server.delay = 1
    with pytest.raises(HTTPUnavailable):
        collect(origin, timeout=0.2)
    server.delay = 0
    for route in ["//example.com/x", "http://example.com/", "/x#fragment", "/x\\y"]:
        with pytest.raises(HTTPUnavailable):
            observe_http(
                origin=origin,
                fixture=json.dumps({"method": "GET", "route": route}).encode(),
                expected_status=200,
                response_fields=("items",),
            )
    request = b'{"method":"POST","route":"/items","body":{"id":1}}'
    with pytest.raises(HTTPUnavailable):
        observe_http(
            origin=origin,
            fixture=request,
            expected_status=200,
            response_fields=("items",),
        )
    resets = []

    def reset():
        resets.append(server.mutations)
        server.mutations = 0

    for _ in range(2):
        assert observe_http(
            origin=origin,
            fixture=request,
            expected_status=200,
            response_fields=("items",),
            reset_disposable=reset,
        ).status_matches
    assert resets == [0, 1, 0, 1]


def test_http_capture_and_native_gate(tmp_path, monkeypatch, endpoint):
    server, origin = endpoint
    workspace = tmp_path / "workspace"
    subprocess.run(["sh", str(FIXTURE / "bootstrap.sh"), str(workspace)], check=True)
    monkeypatch.setenv("PATH", f"{Path(sys.executable).parent}:{os.environ['PATH']}")
    fixture = workspace / "reviewed/request.json"
    fixture.write_bytes(REQUEST)
    observer = workspace / "reviewed/observer.py"
    observer.write_text(f"""import hashlib, json
from pathlib import Path
from code_scout.verification.behavior.http import observe_http
fixture = Path("reviewed/request.json").read_bytes()
result = observe_http(origin={origin!r}, fixture=fixture, expected_status=400,
                      response_fields=("items",), timeout=0.8)
print(json.dumps({{"observations": [{{"scenario_id": "price",
    "fixture_sha256": hashlib.sha256(fixture).hexdigest(),
    "health": {{"price-document": True}}, "document": result.document.decode()}}]}}))
""")
    # A reviewed error response is just as comparable as a successful response.
    server.response = 400, b'{"items":[1,2]}'
    candidate = workspace / "outputs/price.json"

    def precollect():
        result = observe_http(
            origin=origin,
            fixture=REQUEST,
            expected_status=400,
            response_fields=("items",),
        )
        candidate.write_bytes(result.document)
        return result

    healthy = precollect()
    assert healthy.status_matches
    definition = load_behavior(workspace, profile="demo")
    manifest = tmp_path / "capture.json"
    manifest.write_text(
        json.dumps(
            {
                "source_revision": "a" * 40,
                "source_content_sha256": "b" * 64,
                "observer_sha256": hashlib.sha256(observer.read_bytes()).hexdigest(),
                "scenario_digest": definition.definition_digest,
                "observations": [
                    {
                        "scenario_id": "price",
                        "document": healthy.document.decode(),
                        "fixture_sha256": hashlib.sha256(REQUEST).hexdigest(),
                        "health": {"price-document": healthy.status_matches},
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
    old_hash = hashlib.sha256(baseline.read_bytes()).hexdigest()
    baseline.write_bytes(Path(proposal["path"]).read_bytes())
    policy = workspace / "behavior.toml"
    policy.write_text(policy.read_text().replace(old_hash, proposal["sha256"]))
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
    change = cli(workspace, "change", "begin", "US-013", "--session", session)[
        "change_id"
    ]
    for member in ("api", "client"):
        state = workspace / member / "src/state.txt"
        state.write_text(state.read_text() + "contract=ready\n")
    for status, body, expected, path in [
        (400, b'{"items":[1,2]}', 0, None),
        (200, b'{"items":[1,2]}', 1, "/status"),
        (400, b'{"items":[1,3]}', 1, "/body/items/1"),
        (400, b"malformed", 2, None),
        (302, b'{"items":[1,2]}', 2, None),
    ]:
        server.response = status, body
        if expected != 2:
            precollect()
        report = cli(
            workspace, "behavior", "compare", "--profile", "demo", expected=expected
        )
        assert report["passed"] is (expected == 0)
        if path:
            assert report["checks"][0]["differences"][0]["path"] == path
        run = cli(workspace, "change", "verify", change, expected=expected)
        assert [gate["exit_code"] for gate in run["gates"]] == [0, 0, 0, expected]
        assert run["gates"][-1]["evidence_complete"] is (expected != 2)
    server.response = 400, b'{"items":[1,2]}'
    precollect()
    server.delay = 2
    cli(workspace, "behavior", "compare", "--profile", "demo", expected=2)

    run = cli(workspace, "change", "verify", change, expected=2)
    assert run["gates"][-1]["exit_code"] == 2
    assert not run["gates"][-1]["evidence_complete"]
