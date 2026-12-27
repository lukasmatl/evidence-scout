"""Offline scenario contract and native session protection controls."""

import hashlib
import shutil
import subprocess
from pathlib import Path

import pytest

from ai_factory.skills.skill_policy import pinned_policy_steps
from code_scout.core.errors import ConfigError
from code_scout.verification import MemberRole, begin_session, verify
from code_scout.verification.behavior import load_behavior
from code_scout.verification.policy import load_verification_policy

EXAMPLE = Path(__file__).parents[1] / "fixtures/behavior/behavior.toml"
SOURCE = EXAMPLE.read_text()
BASELINE = "a" * 64


def _write(workspace: Path, source: str = SOURCE) -> None:
    (workspace / "behavior.toml").write_text(source)


def test_reviewed_definition_digest_excludes_baseline_pointer(tmp_path):
    _write(tmp_path)
    before = load_behavior(tmp_path, profile="demo")
    assert before.scenarios[0].assertions[0].rule == "exact-json"
    assert before.scenarios[0].candidate_path == "outputs/price.json"
    assert before.max_json_bytes == 1048576
    assert before.baseline.sha256 == BASELINE
    assert before.source_digest == hashlib.sha256(SOURCE.encode()).hexdigest()

    _write(tmp_path, SOURCE.replace(BASELINE, "b" * 64))
    promoted = load_behavior(tmp_path, profile="demo")
    assert promoted.definition_digest == before.definition_digest
    assert promoted.source_digest != before.source_digest

    _write(tmp_path, SOURCE.replace("price-document", "price-response"))
    assert load_behavior(tmp_path, profile="demo").definition_digest != (
        before.definition_digest
    )


@pytest.mark.parametrize(
    "source",
    [
        SOURCE.replace("schema_version = 1", "schema_version = 2"),
        SOURCE.replace("schema_version = 1", "schema_version = true"),
        SOURCE.replace('profile = "demo"', 'profile = "other"'),
        SOURCE.replace("schema_version = 1", "schema_version = 1\nunknown = 2"),
        SOURCE.replace("1048576", "0"),
        SOURCE.replace("max_differences = 100", "max_differences = true"),
        SOURCE.split("[[scenarios.assertions]]")[0] + "assertions = []\n",
        SOURCE.split("[[scenarios]]")[0],
        SOURCE + SOURCE[SOURCE.index("[[scenarios]]") :],
        SOURCE + SOURCE[SOURCE.index("[[scenarios.assertions]]") :],
        SOURCE.replace("exact-json", "subset"),
        SOURCE.replace("file-json", "http"),
        SOURCE.replace("reviewed/request.json", "../request.json"),
        SOURCE.replace("reviewed/request.json", "/request.json"),
        SOURCE.replace("reviewed/request.json", "outputs/price.json"),
        SOURCE.replace("outputs/price.json", "reviewed/baseline.json"),
        SOURCE.replace(BASELINE, "invalid"),
        SOURCE.replace("schema_version = 1", "schema_version = 1\nschema_version = 1"),
    ],
)
def test_invalid_behavior_rejected(tmp_path, source):
    _write(tmp_path, source)
    with pytest.raises(ConfigError):
        load_behavior(tmp_path, profile="demo")


@pytest.mark.parametrize("path", ["behavior.toml", "reviewed", "outputs"])
def test_symlink_escape_rejected(tmp_path, path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    target = tmp_path / "outside"
    if path == "behavior.toml":
        target.write_text(SOURCE)
    else:
        _write(workspace)
        target.mkdir()
    (workspace / path).symlink_to(target)
    with pytest.raises(ConfigError, match="escapes workspace"):
        load_behavior(workspace, profile="demo")


@pytest.mark.parametrize(
    ("mutation", "outcome"),
    [
        ("none", "VERIFIED"),
        ("candidate", "VERIFIED"),
        ("scenario-bytes", "INVALIDATED"),
        ("baseline-selection", "INVALIDATED"),
        ("reference", "INVALIDATED"),
        ("observer", "INVALIDATED"),
    ],
)
def test_native_session_protects_reviewed_behavior(tmp_path, mutation, outcome):
    repo = tmp_path / "api"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / "source.txt").write_text("candidate")
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.invalid",
            "commit",
            "-qm",
            "fixture",
        ],
        check=True,
    )
    shutil.copyfile(EXAMPLE, tmp_path / "behavior.toml")
    reviewed = tmp_path / "reviewed"
    reviewed.mkdir()
    (reviewed / "observer.py").write_text("print('observer control')\n")
    (reviewed / "request.json").write_text("{}")
    (reviewed / "baseline.json").write_text('{"price":100}')
    outputs = tmp_path / "outputs"
    outputs.mkdir()
    (outputs / "price.json").write_text('{"price":100}')
    policy = tmp_path / "verification.toml"
    policy.write_text("""
schema_version = 1
[profiles.demo]
workspace_input_paths = ["outputs/price.json"]
workspace_protected_paths = [
    "behavior.toml", "reviewed/observer.py", "reviewed/request.json",
    "reviewed/baseline.json",
]
[profiles.demo.repositories.api]
[[profiles.demo.steps]]
id = "behavior-observer-control"
scope = "workspace"
repositories = ["api"]
argv = ["python3", "reviewed/observer.py"]
""")
    profile = load_verification_policy(policy).profiles["demo"]
    assert profile.gates[0].argv == ("python3", "reviewed/observer.py")
    raw = policy.read_bytes()
    assert pinned_policy_steps(raw, hashlib.sha256(raw).hexdigest(), "demo")[0][
        "argv"
    ] == list(profile.gates[0].argv)
    load_behavior(tmp_path, profile="demo")
    session = begin_session(
        workspace_root=tmp_path,
        repositories=(("api", "api", MemberRole.EDITABLE),),
        policy_path=policy,
        profile_id="demo",
    )
    if mutation == "candidate":
        (outputs / "price.json").write_text('{"price":125}')
    elif mutation == "scenario-bytes":
        _write(tmp_path, SOURCE + "\n# reviewed bytes changed\n")
    elif mutation == "baseline-selection":
        _write(tmp_path, SOURCE.replace(BASELINE, "b" * 64))
    elif mutation == "reference":
        (reviewed / "baseline.json").write_text('{"price":125}')
    elif mutation == "observer":
        (reviewed / "observer.py").write_text("print('changed')\n")
    result = verify(workspace_root=tmp_path, session_id=session.id)
    assert result["outcome"] == outcome
    print(f"{mutation}: {result['outcome']}")


EXCEPTION = """
[[scenarios.assertions.exceptions]]
path = "/timestamp"
kind = "volatile"
reason = "Clock varies"
"""


def test_reviewed_exception_is_bound_to_definition(tmp_path):
    _write(tmp_path)
    original = load_behavior(tmp_path, profile="demo")
    _write(tmp_path, SOURCE + EXCEPTION)
    reviewed = load_behavior(tmp_path, profile="demo")
    rule = reviewed.scenarios[0].assertions[0].exceptions[0]
    assert rule.path == "/timestamp"
    assert reviewed.definition_digest != original.definition_digest
    _write(tmp_path, SOURCE + EXCEPTION.replace("Clock varies", "Reviewed reason"))
    assert load_behavior(tmp_path, profile="demo").definition_digest != (
        reviewed.definition_digest
    )


@pytest.mark.parametrize(
    "exception",
    [
        EXCEPTION.replace("/timestamp", "/*"),
        EXCEPTION.replace("Clock varies", ""),
        EXCEPTION + EXCEPTION,
        EXCEPTION + EXCEPTION.replace("/timestamp", "/timestamp/child"),
        EXCEPTION.replace('kind = "volatile"', 'kind = "delta"'),
        EXCEPTION + 'before = "1"\n',
        EXCEPTION + 'unknown = "value"\n',
    ],
)
def test_invalid_reviewed_exception(tmp_path, exception):
    _write(tmp_path, SOURCE + exception)
    with pytest.raises(ConfigError):
        load_behavior(tmp_path, profile="demo")
