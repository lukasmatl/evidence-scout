"""Offline baseline capture controls using synthetic local files."""

import hashlib
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import pytest

from code_scout.verification.behavior import baseline, load_behavior
from code_scout.verification.behavior.baseline import (
    BaselineError,
    Capture,
    Observation,
    capture_baseline,
    read_reviewed_baseline,
)
from code_scout.verification.behavior.comparison import InvalidObservation


def sha(data):
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def known_good(tmp_path):
    workspace = tmp_path / "known good"
    reviewed = workspace / "reviewed"
    reviewed.mkdir(parents=True)
    source = (Path(__file__).parents[1] / "fixtures/behavior/behavior.toml").read_text()
    source = source.replace(
        '[baseline]\npath = "reviewed/baseline.json"\nsha256 = "' + "a" * 64 + '"\n',
        "",
    )
    source += """
[[scenarios]]
id = "stock"
kind = "file-json"
fixture_path = "reviewed/stock.json"
candidate_path = "outputs/stock.json"

[[scenarios.assertions]]
id = "stock-document"
rule = "exact-json"
"""
    (workspace / "behavior.toml").write_text(source)
    (reviewed / "observer.py").write_text("# Synthetic observer identity\n")
    (reviewed / "request.json").write_bytes(b'{"product":"sample"}')
    (reviewed / "stock.json").write_bytes(b'{"product":"sample"}')
    profile = load_behavior(workspace, profile="demo")
    capture = Capture(
        "1" * 40,
        sha(b"synthetic known-good source"),
        sha((reviewed / "observer.py").read_bytes()),
        profile.definition_digest,
        (
            Observation(
                "price",
                b'{ "price": 100 }\n',
                sha((reviewed / "request.json").read_bytes()),
                (("price-document", True),),
            ),
            Observation(
                "stock",
                b'{"stock":3}',
                sha((reviewed / "stock.json").read_bytes()),
                (("stock-document", True),),
            ),
        ),
    )
    return workspace, capture, tmp_path / "proposals"


def publish(known_good, capture=None, output=None):
    workspace, original, directory = known_good
    return capture_baseline(
        workspace,
        profile="demo",
        capture=capture or original,
        output_dir=output or directory,
    )


def test_capture_reuse_and_explicit_promotion(known_good):
    workspace, original, directory = known_good
    first = publish(known_good)
    data = first.path.read_bytes()
    assert first.sha256 == sha(data)
    assert first.coverage == ("price", "stock")
    assert first.path.parent == directory
    decoded = json.loads(data)
    assert decoded["source_revision"] == original.source_revision
    assert decoded["source_content_sha256"] == original.source_content_sha256
    assert decoded["observer_sha256"] == original.observer_sha256
    assert decoded["scenario_digest"] == original.scenario_digest
    assert (
        decoded["observations"][0]["document"].encode()
        == original.observations[0].document
    )
    assert (
        publish(known_good, replace(original, observations=original.observations[::-1]))
        == first
    )
    with pytest.raises(BaselineError, match="No explicitly reviewed"):
        read_reviewed_baseline(workspace, profile="demo")

    selected = workspace / "reviewed/baseline.json"
    selected.write_bytes(data)
    policy = workspace / "behavior.toml"
    with policy.open("a") as stream:
        stream.write(
            '\n[baseline]\npath = "reviewed/baseline.json"\n'
            f'sha256 = "{first.sha256}"\n'
        )
    assert read_reviewed_baseline(workspace, profile="demo") == data
    changed = replace(original.observations[0], document=b'{"price":125}')
    assert (
        publish(
            known_good,
            replace(original, observations=(changed, original.observations[1])),
        )
        != first
    )
    assert read_reviewed_baseline(workspace, profile="demo") == data
    selected.write_bytes(data + b" ")
    with pytest.raises(BaselineError, match="digest mismatch"):
        read_reviewed_baseline(workspace, profile="demo")


@pytest.mark.parametrize(
    "field,value",
    [
        ("source_revision", ""),
        ("source_content_sha256", ""),
        ("observer_sha256", "0" * 64),
        ("scenario_digest", "0" * 64),
    ],
)
def test_bad_provenance(known_good, field, value):
    with pytest.raises(BaselineError):
        publish(known_good, replace(known_good[1], **{field: value}))
    assert not known_good[2].exists()


@pytest.mark.parametrize(
    "case",
    [
        "missing",
        "duplicate",
        "unknown",
        "unhealthy",
        "partial-health",
        "duplicate-health",
        "unknown-health",
        "nonboolean-health",
        "fixture",
        "invalid-json",
    ],
)
def test_invalid_observations(known_good, case):
    original = known_good[1]
    first, second = original.observations
    samples = {
        "missing": (first,),
        "duplicate": (first, first),
        "unknown": (first, replace(second, scenario_id="unknown")),
        "unhealthy": (replace(first, health=(("price-document", False),)), second),
        "partial-health": (replace(first, health=()), second),
        "duplicate-health": (replace(first, health=first.health * 2), second),
        "unknown-health": (replace(first, health=(("unknown", True),)), second),
        "nonboolean-health": (replace(first, health=(("price-document", 1),)), second),
        "fixture": (replace(first, fixture_sha256="0" * 64), second),
        "invalid-json": (replace(first, document=b"{"), second),
    }
    with pytest.raises((BaselineError, InvalidObservation)):
        publish(known_good, replace(original, observations=samples[case]))
    assert not known_good[2].exists()


def test_size_and_location(known_good, monkeypatch):
    with pytest.raises(BaselineError, match="outside"):
        publish(known_good, output=known_good[0] / "outputs")
    monkeypatch.setattr(baseline, "MAX_BUNDLE_BYTES", 256)
    with pytest.raises(BaselineError, match="byte limit"):
        publish(known_good)
    assert not known_good[2].exists()


def test_concurrent_publication(known_good):
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: publish(known_good), range(16)))
    assert all(result == results[0] for result in results)
    assert list(known_good[2].iterdir()) == [results[0].path]


def test_interrupted_publication_and_tampered_destination(known_good, monkeypatch):
    def interrupted(*args):
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(baseline.os, "link", interrupted)
        with pytest.raises(KeyboardInterrupt):
            publish(known_good)
    assert list(known_good[2].iterdir()) == []
    result = publish(known_good)
    original = result.path.read_bytes()
    with monkeypatch.context() as patch:
        patch.setattr(baseline.os, "link", interrupted)
        with pytest.raises(KeyboardInterrupt):
            publish(known_good)
    assert result.path.read_bytes() == original
    result.path.write_bytes(b"tampered")
    with pytest.raises(BaselineError, match="digest mismatch"):
        publish(known_good)
    assert result.path.read_bytes() == b"tampered"


def test_installed_capture_cli(known_good, tmp_path):
    workspace, capture, directory = known_good
    manifest = tmp_path / "capture input.json"
    payload = {
        "source_revision": capture.source_revision,
        "source_content_sha256": capture.source_content_sha256,
        "observer_sha256": capture.observer_sha256,
        "scenario_digest": capture.scenario_digest,
        "observations": [
            {
                "scenario_id": item.scenario_id,
                "document": item.document.decode(),
                "fixture_sha256": item.fixture_sha256,
                "health": dict(item.health),
            }
            for item in capture.observations
        ],
    }
    directory = tmp_path / "baseline proposals"
    cli = Path(sys.executable).parent / "code-scout"
    args = [
        str(cli),
        "behavior",
        "capture",
        "--workspace",
        str(workspace),
        "--profile",
        "demo",
        "--manifest",
        str(manifest),
        "--output",
        str(directory),
        "--format",
        "json",
    ]

    def invoke(argv, expected):
        result = subprocess.run(
            argv, cwd=tmp_path, capture_output=True, text=True, timeout=30, check=False
        )
        print(f"{argv!r}: exit {result.returncode}")
        assert result.returncode == expected, result.stderr
        return result

    invoke([str(cli), "behavior", "capture", "--help"], 0)
    payload["observations"][0]["health"]["price-document"] = False
    manifest.write_text(json.dumps(payload))
    invoke(args, 2)
    assert not directory.exists()
    selected = workspace / "reviewed/baseline.json"
    assert not selected.exists()

    payload["observations"][0]["health"]["price-document"] = True
    manifest.write_text(json.dumps(payload))
    first = json.loads(invoke(args, 0).stdout)
    bundle = Path(first["path"]).read_bytes()
    assert first["bundle_id"] == first["sha256"] == sha(bundle)
    assert first["coverage"] == ["price", "stock"]
    assert json.loads(invoke(args, 0).stdout) == first
    selected.write_bytes(bundle)
    policy = workspace / "behavior.toml"
    with policy.open("a") as stream:
        stream.write(
            '\n[baseline]\npath = "reviewed/baseline.json"\n'
            f'sha256 = "{first["sha256"]}"\n'
        )
    policy_bytes = policy.read_bytes()
    payload["observations"][0]["document"] = '{"price":125}'
    manifest.write_text(json.dumps(payload))
    second = json.loads(invoke(args, 0).stdout)
    assert second["sha256"] != first["sha256"]
    assert selected.read_bytes() == bundle
    assert policy.read_bytes() == policy_bytes
    existing = set(directory.iterdir())
    payload["observations"][0]["document"] = "invalid"
    manifest.write_text(json.dumps(payload))
    invoke(args, 2)
    assert set(directory.iterdir()) == existing
    assert selected.read_bytes() == bundle
    assert policy.read_bytes() == policy_bytes
    invoke([str(cli), "behavior", "capture", "--profile", "demo"], 2)
    invoke([str(cli.parent / "factory"), "--help"], 0)
