"""Validate the frozen TypeScript characterization without Node or archives."""

import base64
import hashlib
import json
from pathlib import Path

import pytest

BASELINE = Path(__file__).parents[1] / "fixtures" / "baseline"


def load(name):
    return json.loads((BASELINE / f"{name}.json").read_text())


@pytest.mark.parametrize("name", sorted(load("normalized")))
def test_raw_and_normalized_agree(name):
    raw = load("raw")[name]
    expected = load("normalized")[name]
    assert raw["exit"] == expected["exit"]
    if expected["keys"]:
        result = json.loads(raw["stdout"])
        assert sorted(result) == expected["keys"]
        assert result.get("status") == expected["status"]
        assert [d["code"] for d in result.get("diagnostics", [])] == expected[
            "diagnostics"
        ]
        assert result["exitCode"] == raw["exit"]
        assert raw["stderr"] == ""
    elif name.startswith("help") and not name.startswith("helper"):
        assert raw["exit"] == 0
        assert raw["stdout"]


@pytest.mark.parametrize(
    ("name", "exit_code", "diagnostic"),
    [
        ("missing-scout", 2, "CODE_SCOUT_REQUIRED"),
        ("malformed-evidence", 2, "invalid-json"),
        ("stale-plan", 3, "stale-design-input"),
        ("update-coverage-lost", 4, "update-required-coverage-lost"),
        ("init-interrupted", 5, "init-interrupted"),
        ("equip-interrupted", 5, "equip-interrupted"),
        ("unknown-command", 64, "invalid-invocation"),
    ],
)
def test_negative_baseline(name, exit_code, diagnostic):
    result = load("normalized")[name]
    assert result["exit"] == exit_code
    assert diagnostic in result["diagnostics"]
    if exit_code != 5:
        assert json.loads(load("raw")[name]["stdout"])["writeSet"] == []


def test_center_images_preserve_owner_bytes():
    images = load("images")
    assert images["repository-before"] == images["repository-after"]
    assert images["fresh-center"] == images["init-interrupted"]
    assert images["fresh-center"] == images["init-recovered"]
    assert images["equipped-center"] == images["equip-recovered"]
    owner = images["customized-before-equip"]["owner.txt"]
    assert base64.b64decode(owner["bytes"]) == b"Owner notes\n"
    assert owner["mode"] == 0o640
    for name in ["equipped-center", "customized-center", "reversed-center"]:
        assert images[name]["owner.txt"] == owner
    assert any(p.startswith("skills/") for p in images["equipped-center"])
    assert not any(p.startswith("skills/") for p in images["reversed-center"])
    assert (
        base64.b64decode(images["reversed-center"]["FACTORY.md"]["bytes"])
        == b"Owner edit\n"
    )


def test_setup_recover_and_replay():
    raw = load("raw")
    for name, section, outcome in [
        ("init-recover", "publication", "already-published"),
        ("init-repeat", "publication", "already-published"),
        ("equip-repeat", "equip", "already-equipped"),
    ]:
        assert raw[name]["exit"] == 0
        assert json.loads(raw[name]["stdout"])[section]["outcome"] == outcome


def test_init_plan_managed_bytes():
    report = json.loads(load("raw")["init-plan"]["stdout"])
    files = report["plan"]["files"] + report["plan"]["git"]["files"]
    published = load("images")["fresh-center"]
    for file in files:
        image = published[file["path"]]
        content = base64.b64decode(image["bytes"])
        assert content == file["content"].encode()
        assert hashlib.sha256(content).hexdigest() == file["sha256"]
