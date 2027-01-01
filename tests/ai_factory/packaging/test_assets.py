import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from ai_factory.resources.asset_store import (
    ASSET_ROOT,
    MANIFEST,
    AssetError,
    verify_assets,
)

from ..setup.test_init_plan import reviewed_setup
from ..skills.test_skill_tickets import seed

ROOT = Path(__file__).resolve().parents[3]
VERIFIER_MODULES = (
    "ai_factory.resources.asset_store",
    "ai_factory.asset_store",
)
ROOT_PYTHON = {
    "__init__.py", "asset_store.py", "skill_tools.py",
    "setup_all.py", "setup_state.py", "setup_tui.py",
}
AGENT = "assets/agents/site-worker/agent.json"


@pytest.fixture
def copied_assets(tmp_path):
    shutil.copytree(ASSET_ROOT / "assets", tmp_path / "assets")
    return tmp_path


def test_staged_assets():
    assert {path.name for path in ASSET_ROOT.glob("*.py")} == ROOT_PYTHON
    assert not list((ASSET_ROOT / "assets").rglob("*.py"))
    assets = verify_assets()
    assert set(assets) == {
        path.relative_to(ASSET_ROOT).as_posix()
        for path in (ASSET_ROOT / "assets").rglob("*")
        if path.is_file() and path != ASSET_ROOT / MANIFEST
        and not path.name.startswith(".")
    }
    schemas = {
        path.removeprefix("assets/schemas/")
        for path in assets
        if path.startswith("assets/schemas/") and path.endswith(".json")
    }
    assert schemas == {
        "artifact-v1.schema.json",
        "ofs/common.schema.json",
        "ofs/factory.schema.json",
        "ofs/worker.schema.json",
        "r03-extension.schema.json",
    }
    catalog = json.loads(assets["assets/skills/catalog.json"])
    assert not any(path.endswith("/LICENSE.txt") for path in assets)
    assert len(catalog["skills"]) == 102
    for skill in catalog["skills"]:
        assert skill["path"] in assets
        if skill["pack"] == "ralph":
            assert skill["notices"] == ["assets/licenses/ralph-tui.txt"]
            assert skill["provenance"]["review"] == "pending"
            continue
        if skill["pack"] == "code_scout" or skill["name"] in {
            "local-implementation", "local-evidence", "deployment-readiness",
            "ai-factory",
            "command-center-design",
        }:
            assert skill["notices"] == []
            assert skill["provenance"]["origin"] == "local"
            assert "license" not in skill["provenance"]
        else:
            assert "assets/licenses/lstack-skill.txt" in skill["notices"]
    for category in ("agents", "profiles", "templates", "schemas"):
        assert any(p.startswith(f"assets/{category}/") for p in assets)


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ("remove", "missing-asset"),
        ("modify", "asset-digest-mismatch"),
        ("symlink", "unsafe-asset"),
        ("directory", "unsafe-asset"),
    ],
)
def test_invalid_asset(copied_assets, change, code):
    path = copied_assets / AGENT
    data = path.read_bytes()
    path.unlink()
    if change == "modify":
        path.write_bytes(data + b"\n")
    elif change == "symlink":
        outside = copied_assets / "outside"
        outside.write_bytes(data)
        path.symlink_to(outside)
    elif change == "directory":
        path.mkdir()
    with pytest.raises(AssetError, match=f"{code}: {AGENT}"):
        verify_assets(copied_assets)


@pytest.mark.parametrize(
    "unsafe", ["../outside", "assets/../outside", "/tmp/file", "assets/agents/x\\y.md"]
)
def test_unsafe_manifest_path(copied_assets, unsafe):
    path = copied_assets / MANIFEST
    manifest = json.loads(path.read_bytes())
    manifest["assets"]["sha256ByPath"][unsafe] = "0" * 64
    path.write_text(json.dumps(manifest))
    with pytest.raises(AssetError, match="unsafe-asset"):
        verify_assets(copied_assets)


def test_missing_pin(copied_assets):
    path = copied_assets / MANIFEST
    manifest = json.loads(path.read_bytes())
    del manifest["assets"]["sha256ByPath"][AGENT]
    path.write_text(json.dumps(manifest))
    with pytest.raises(AssetError, match="manifest-digest-mismatch"):
        verify_assets(copied_assets)


def check_verifier(python, cwd, code, stdout="", stderr="", env=None):
    for module in VERIFIER_MODULES:
        result = subprocess.run(
            [str(python), *(("-I",) if env is None else ()), "-m", module],
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
        )
        assert (result.returncode, result.stdout, result.stderr) == (
            code,
            stdout,
            stderr,
        )


def test_source_lookup_from_unrelated_directory(tmp_path):
    source = tmp_path / "source"
    package = source / "ai_factory"
    shutil.copytree(ASSET_ROOT, package, ignore=shutil.ignore_patterns("__pycache__"))
    cwd = tmp_path / "unrelated"
    cwd.mkdir()
    env = {**os.environ, "PYTHONPATH": str(source)}
    expected = f"Verified {len(verify_assets())} Factory assets.\n"
    check_verifier(sys.executable, cwd, 0, expected, env=env)
    asset = package / AGENT
    asset.write_bytes(asset.read_bytes() + b"\n")
    check_verifier(
        sys.executable, cwd, 2, stderr=f"asset-digest-mismatch: {AGENT}\n", env=env
    )
    asset.unlink()
    check_verifier(sys.executable, cwd, 2, stderr=f"missing-asset: {AGENT}\n", env=env)


def test_clean_wheel_install(tmp_path):
    project = ROOT
    wheel_dir = tmp_path / "wheel"
    subprocess.run(
        ["uv", "build", "--wheel", "--offline", "--out-dir", str(wheel_dir)],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    )
    (wheel,) = wheel_dir.glob("*.whl")
    assets = verify_assets()
    with zipfile.ZipFile(wheel) as archive:
        assert {
            Path(name).name
            for name in archive.namelist()
            if Path(name).parent == Path("ai_factory") and name.endswith(".py")
        } == ROOT_PYTHON
        assert "ai_factory/resources/asset_store.py" in archive.namelist()
        actual = {
            name.removeprefix("ai_factory/"): archive.read(name)
            for name in archive.namelist()
            if name.startswith("ai_factory/assets/")
        }
        assert actual == {**assets, MANIFEST: (ASSET_ROOT / MANIFEST).read_bytes()}
    venv = tmp_path / "env"
    subprocess.run(
        ["uv", "venv", "--python", sys.executable, str(venv)],
        check=True,
        capture_output=True,
        text=True,
    )
    python = venv / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    subprocess.run(
        ["uv", "sync", "--locked", "--offline", "--no-dev", "--no-install-project"],
        cwd=project,
        env={**os.environ, "UV_PROJECT_ENVIRONMENT": str(venv)},
        check=True,
        capture_output=True,
        text=True,
    )
    subprocess.run(
        [
            "uv",
            "pip",
            "install",
            "--offline",
            "--no-deps",
            "--python",
            str(python),
            str(wheel),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    expected = f"Verified {len(verify_assets())} Factory assets.\n"
    check_verifier(python, tmp_path, 0, expected)
    raw = subprocess.check_output(
        [
            str(python),
            "-I",
            "-c",
            "import json, socket; "
            "socket.socket = None; "
            "from ai_factory.equip.bundled import bundled_catalog; "
            "print(json.dumps(bundled_catalog()))",
        ],
        cwd=tmp_path,
    )
    errors, skills = json.loads(raw)
    assert not errors
    metadata = {row["id"]: row["metadata"] for row in skills}
    assert metadata["factory-review"] is None
    expected = {
        "frontend-engineering": (["design.ui"], ["test-ui-script-declared"]),
        "accessibility-review": (
            ["design.accessibility"],
            ["test-a11y-script-declared"],
        ),
        "performance-review": (
            ["frontend.performance"],
            ["bench-render-script-declared"],
        ),
        "seo-review": (["frontend.seo"], ["check-seo-script-declared"]),
        "factory-property-testing": (
            ["verification.properties", "verification.numerical-correctness"],
            ["test-numeric-properties-script-declared"],
        ),
        "factory-architect": (["planning.architecture"], ["instructions"]),
        "factory-verification-design": (
            ["verification.acceptance", "verification.integration", "verification.cli"],
            ["test-script-declared", "ci-definition", "script-source"],
        ),
        "factory-story": (
            ["delivery.implementation"],
            ["test-script-declared", "ci-definition"],
        ),
        "factory-verify": (
            ["verification.acceptance"],
            ["test-script-declared", "ci-definition"],
        ),
        "local-implementation": (["delivery.implementation"], ["ci-definition"]),
        "deployment-readiness": (
            ["operations.deployment-readiness"], ["ci-definition"]
        ),
        "local-evidence": (["evidence.collection"], ["script-source"]),
        "code-scout-cli": (["evidence.collection"], ["instructions", "script-source"]),
    }
    for name, (capabilities, signals) in expected.items():
        assert metadata[name]["capabilities"] == capabilities
        assert metadata[name]["applicability"] == {"any": signals}
    for module in VERIFIER_MODULES:
        blocked = subprocess.run(
            [str(python), "-I", "-m", module, "--release-check"],
            cwd=tmp_path,
            capture_output=True,
            text=True,
        )
        assert blocked.returncode == 2
        assert "Redistribution rights unresolved" in blocked.stderr
    installed = subprocess.check_output(
        [
            str(python),
            "-I",
            "-c",
            "from ai_factory.resources.asset_store import ASSET_ROOT; "
            "from ai_factory.asset_store import ASSET_ROOT as legacy; "
            "assert ASSET_ROOT is legacy; print(ASSET_ROOT)",
        ],
        cwd=tmp_path,
        text=True,
    ).strip()
    legacy_imports = subprocess.run(
        [
            str(python),
            "-I",
            "-c",
            "import sys; import ai_factory; "
            "assert 'ai_factory.commands.cli' not in sys.modules; "
            "assert 'ai_factory.skills.skill_tools' not in sys.modules; "
            "from ai_factory.cli import main; "
            "from ai_factory.commands.cli import main as canonical; "
            "assert main is canonical",
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert legacy_imports.returncode == 0, legacy_imports.stderr
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    root, values, _ = reviewed_setup(workspace)
    factory = python.with_name("factory")
    setup = subprocess.run(
        [
            str(factory),
            "--json",
            "init",
            "plan",
            "--workspace",
            str(root),
            "--destination",
            "center",
            "--assessment",
            values["assessment"],
            "--mapping",
            values["mapping"],
            "--design",
            values["design"],
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert setup.returncode == 0, (setup.stdout, setup.stderr)
    plan = json.loads(setup.stdout)["plan"]
    paths = {file["path"] for file in plan["files"]}
    assert "factory.yaml" in paths
    assert "workers/foreman/worker.md" in paths
    helper = [
        str(python),
        "-I",
        "-m",
        "ai_factory.skills.skill_tools",
        "validate-artifact",
    ]
    empty = subprocess.run(helper, cwd=tmp_path, capture_output=True, text=True)
    assert empty.returncode == 1
    assert empty.stderr == "Each history requires at least one revision\n"
    for module in ("ai_factory.skill_tools", "ai_factory.skills.skill_tools"):
        command_args = [str(python), "-I", "-m", module]
        usage = subprocess.run(
            command_args, cwd=tmp_path, capture_output=True, text=True
        )
        assert (usage.returncode, usage.stdout, usage.stderr) == (
            1,
            "",
            "Usage: python -m ai_factory.skill_tools "
            "<validate-artifact|export-tickets|assess-verification|require-code-scout>\n",
        )
        missing = subprocess.run(
            [*command_args, "require-code-scout", "factory-story"],
            cwd=tmp_path,
            env={**os.environ, "PATH": str(tmp_path)},
            capture_output=True,
            text=True,
        )
        assert missing.returncode == 1
        assert not missing.stdout
        assert missing.stderr.startswith("CODE_SCOUT_REQUIRED:")
    plan = seed(tmp_path)
    ticket_command = [
        str(python),
        "-I",
        "-m",
        "ai_factory.skills.skill_tools",
        "export-tickets",
    ]
    preview = subprocess.run(
        [*ticket_command, str(plan)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert preview.returncode == 0, preview.stderr
    baseline = Path(__file__).parents[1] / "fixtures/baseline"
    golden = json.loads((baseline / "tickets-normalized.json").read_text())
    assert json.loads(preview.stdout) == golden["preview"]
    legacy_preview = subprocess.run(
        [
            str(python),
            "-I",
            "-m",
            "ai_factory.skill_tools",
            "export-tickets",
            str(plan),
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert legacy_preview.returncode == preview.returncode
    assert legacy_preview.stdout == preview.stdout
    assert legacy_preview.stderr == preview.stderr
    approval = tmp_path / "approval.json"
    approval.write_text(json.dumps(golden["approval"]))
    output = tmp_path / "tickets"
    exported = subprocess.run(
        [
            *ticket_command,
            str(plan),
            "--approval",
            str(approval),
            "--output",
            str(output),
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert (exported.returncode, exported.stdout, exported.stderr) == (0, "", "")
    assert {file.name: file.read_text() for file in output.iterdir()} == json.loads(
        (baseline / "tickets-images.json").read_text()
    )
    invalid_policy = subprocess.run(
        [
            str(python),
            "-I",
            "-c",
            "from ai_factory.skills.skill_policy import pinned_policy_steps; "
            "from ai_factory.skills.skill_input import sha256; "
            "raw = b'['; pinned_policy_steps(raw, sha256(raw), 'dev')",
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert invalid_policy.returncode == 1
    assert "Invalid or duplicate policy step field" in invalid_policy.stderr
    schema = Path(installed) / "assets/schemas/artifact-v1.schema.json"
    original_schema = schema.read_bytes()
    schema.write_text("{}")
    invalid = subprocess.run(
        [*helper, "AC-1.json"], cwd=tmp_path, capture_output=True, text=True
    )
    assert invalid.returncode == 1
    assert invalid.stderr == "pin\n"
    schema.write_bytes(original_schema)
    from ai_factory.equip.equip_plan import catalog

    target = catalog(assets)["factory-verify"]["path"]
    assert b"name: factory-verify\n" in (Path(installed) / target).read_bytes()
    installed_asset = Path(installed) / AGENT
    assert (
        hashlib.sha256(installed_asset.read_bytes()).digest()
        == hashlib.sha256(assets[AGENT]).digest()
    )
    installed_asset.write_bytes(assets[AGENT] + b"\n")
    check_verifier(python, tmp_path, 2, stderr=f"asset-digest-mismatch: {AGENT}\n")
    installed_asset.unlink()
    check_verifier(python, tmp_path, 2, stderr=f"missing-asset: {AGENT}\n")


def test_factory_operator_discovery():
    from ai_factory.equip.equip_plan import catalog

    assets = verify_assets()
    skills = catalog(assets)
    operator = skills["ai-factory"]
    assert operator["pack"] == "factory"
    assert b"name: ai-factory\n" in assets[operator["path"]]
    assert skills["factory-verify"]["path"] in assets


def test_optional_skill_metadata(copied_assets):
    from ai_factory.equip.equip_plan import catalog

    key = "assets/skills/engineering/factory-review/agents/openai.yaml"
    metadata = copied_assets / key
    metadata.unlink()
    metadata.parent.rmdir()
    assets = verify_assets(copied_assets)
    assert key not in assets
    assert "factory-review" in catalog(assets)
    metadata.parent.mkdir()
    metadata.write_text("modified")
    with pytest.raises(AssetError, match="asset-digest-mismatch"):
        verify_assets(copied_assets)
    metadata.unlink()
    (metadata.parent.parent / "SKILL.md").unlink()
    with pytest.raises(AssetError, match="missing-asset"):
        verify_assets(copied_assets)
