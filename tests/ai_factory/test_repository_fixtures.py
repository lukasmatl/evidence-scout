from itertools import combinations

import pytest

from ai_factory.equip import recommend

# Each synthetic provider requires an observable repository signal.
PROVIDERS = {
    "integration-tests": ("test-script-declared", ["verification.integration"]),
    "release-check": (
        "ci-definition",
        ["operations.deployment-readiness", "delivery.implementation"],
    ),
    "frontend": ("test-ui-script-declared", ["design.ui", "design.accessibility"]),
    "render-budget": ("bench-render-script-declared", ["frontend.performance"]),
    "architecture-review": (
        "instructions",
        ["planning.architecture", "evidence.collection"],
    ),
    "cli-check": ("script-source", ["verification.cli"]),
    "search-review": ("check-seo-script-declared", ["frontend.seo"]),
    "numeric-properties": (
        "test-numeric-properties-script-declared",
        ["verification.properties", "verification.numerical-correctness"],
    ),
}

REPOSITORIES = {
    "DevCast": (
        {
            "package.json": '{"scripts":{"test":"vitest run"}}',
            ".github/workflows/release.yml": "on: push\njobs: {}",
        },
        {
            "verification.integration",
            "delivery.implementation",
            "operations.deployment-readiness",
        },
    ),
    "VibeMotion": (
        {
            "package.json": (
                '{"scripts":{'
                '"dev":"vite",'
                '"test:ui":"playwright test",'
                '"test:a11y":"axe http://localhost:5173",'
                '"bench:render":"node render-benchmark.js"'
                "}}"
            ),
            "tsconfig.json": "{}",
            "src/Motion.tsx": "export const Motion = () => <button>Play</button>",
        },
        {"design.ui", "design.accessibility", "frontend.performance"},
    ),
    "Evidence Scout": (
        {
            "AGENTS.md": "Record architecture decisions and evidence sources.",
            "scripts/test.sh": "factory --help",
            "pyproject.toml": "[project.scripts]\nfactory='factory:main'",
        },
        {"planning.architecture", "evidence.collection", "verification.cli"},
    ),
    "ConstructCalculators": (
        {
            "package.json": (
                '{"scripts":{'
                '"start":"next start",'
                '"test":"vitest",'
                '"test:ui":"playwright test",'
                '"check:seo":"node audit-sitemap.js",'
                '"test:numeric-properties":"vitest run rounding.property.ts"'
                "}}"
            ),
            "tsconfig.json": "{}",
            "src/area.ts": "export const area = (w:number,h:number) => w*h",
        },
        {
            "frontend.seo",
            "design.ui",
            "verification.properties",
            "verification.numerical-correctness",
        },
    ),
}


def test_repository_recommendations(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    catalog = []
    for name, (signal, capabilities) in PROVIDERS.items():
        metadata = dict(
            capabilities=capabilities,
            workflows=[],
            lifecycle=[],
            agents=["codex"],
            applicability={"any": [signal]},
            prerequisites={"required": [signal]},
            relationships={},
            installation={"scopes": ["project"]},
            maintenance="low",
            risk={"network": False},
        )
        catalog.append(dict(id=name, metadata=metadata))
    monkeypatch.setattr(recommend, "bundled_catalog", lambda: ([], catalog))
    choices = {}
    for index, (label, (files, expected)) in enumerate(REPOSITORIES.items()):
        root = tmp_path / str(index)
        (root / ".git").mkdir(parents=True)
        for name, content in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
        errors, report = recommend.recommend(dict(workspace=str(root), agent=["codex"]))
        assert not errors
        eligible = {
            row["skillId"]: row
            for row in report["recommendations"]
            if row["recommendation"] in {"include", "consider", "reuse"}
        }
        assert expected <= {
            cap for row in eligible.values() for cap in row["capabilities"]
        }, label
        choices[label] = set(eligible)
    for left, right in combinations(choices, 2):
        assert choices[left] != choices[right], (left, right)


def test_offline_delivery_and_evidence(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    choices = {}
    for label in REPOSITORIES:
        root = tmp_path / str(len(choices))
        (root / ".git").mkdir(parents=True)
        for name, content in REPOSITORIES[label][0].items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
        errors, report = recommend.recommend(dict(workspace=str(root), agent=["codex"]))
        assert not errors
        rows = {row["skillId"]: row for row in report["recommendations"]}
        assert rows["factory-review"]["recommendation"] == "unknown"
        choices[label] = {
            name: row["evidence"]
            for name, row in rows.items()
            if row["recommendation"] in {"include", "consider", "reuse"}
        }
        assert all(choices[label].values())
        if label == "DevCast":
            for name in ("factory-story", "factory-verify"):
                assert rows[name]["recommendation"] == "blocked"
                assert rows[name]["missingPrerequisites"]
    assert choices["DevCast"] == {
        "local-implementation": ["ci-definition"],
        "deployment-readiness": ["ci-definition"],
        "factory-verification-design": ["ci-definition", "test-script-declared"]
    }
    assert choices["Evidence Scout"] == {
        "local-evidence": ["script-source"],
        "factory-architect": ["instructions"],
        "factory-verification-design": ["script-source"],
    }

    assert choices["VibeMotion"] == {
        "frontend-engineering": ["test-ui-script-declared"],
        "accessibility-review": ["test-a11y-script-declared"],
        "performance-review": ["bench-render-script-declared"],
    }
    assert choices["ConstructCalculators"] == {
        "frontend-engineering": ["test-ui-script-declared"],
        "seo-review": ["check-seo-script-declared"],
        "factory-property-testing": ["test-numeric-properties-script-declared"],
        "factory-verification-design": ["test-script-declared"],
    }


def test_generic_scripts_leave_specialist_needs_unknown(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    root = tmp_path / "ConstructCalculators"
    (root / ".git").mkdir(parents=True)
    (root / "package.json").write_text(
        '{"name":"vibemotion",'
        '"scripts":{"start":"next start","test":"vitest","dev":"vite"}}'
    )
    (root / "tsconfig.json").write_text("{}")
    errors, report = recommend.recommend(dict(workspace=str(root), agent=["codex"]))
    assert not errors
    rows = {row["skillId"]: row for row in report["recommendations"]}
    for provider in ("local-implementation", "deployment-readiness", "local-evidence"):
        assert rows[provider]["recommendation"] in {"unknown", "blocked"}
        assert not rows[provider]["evidence"]
    for name in (
        "frontend-engineering",
        "accessibility-review",
        "performance-review",
        "seo-review",
        "factory-property-testing",
    ):
        assert rows[name]["recommendation"] == "unknown"
        assert not rows[name]["evidence"]


@pytest.fixture(scope="module")
def packaged_results(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("repositories")
    import json
    import os
    import subprocess
    import sys
    from pathlib import Path

    def snapshot(directory):
        return {
            path.relative_to(directory): path.read_bytes() if path.is_file() else None
            for path in directory.rglob("*")
        }

    missing = {}
    selections = {}
    for index, (label, (files, expected)) in enumerate(REPOSITORIES.items()):
        decisions = []
        for name in (label, f"anonymous-{index}"):
            base = tmp_path / str(len(decisions)) / str(index)
            home = base / "home"
            home.mkdir(parents=True)
            root = base / name
            (root / ".git").mkdir(parents=True)
            for filename, content in files.items():
                path = root / filename
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content)
            before = snapshot(base)
            result = subprocess.run(
                [
                    str(Path(sys.executable).with_name("factory")),
                    "equip",
                    "recommend",
                    "--workspace",
                    str(root),
                    "--agent",
                    "codex",
                    "--json",
                ],
                env={"HOME": str(home), "PATH": os.defpath, "UV_OFFLINE": "1"},
                capture_output=True,
                text=True,
            )
            report = json.loads(result.stdout)
            assert result.returncode in (0, 2), report["diagnostics"]
            assert snapshot(base) == before
            assert not report["writeSet"]
            rows = {row["skillId"]: row for row in report["recommendations"]}
            decisions.append(
                {
                    key: (
                        row["recommendation"],
                        sorted(row["capabilities"]),
                        sorted(row["evidence"]),
                    )
                    for key, row in rows.items()
                }
            )
            eligible = {
                key
                for key, row in rows.items()
                if row["recommendation"] in {"include", "reuse", "consider"}
            }
            assert eligible and all(rows[key]["evidence"] for key in eligible)
            covered = {cap for key in eligible for cap in rows[key]["capabilities"]}
            missing[label] = expected - covered
            selections[label] = eligible
        assert decisions[0] == decisions[1], label
    return selections, missing


def test_packaged_cli_selections(packaged_results):
    selections, _ = packaged_results
    assert len(selections) == 4
    for left, right in combinations(selections, 2):
        assert selections[left] != selections[right], (left, right)


def test_packaged_expected_emphasis(packaged_results):
    _, missing = packaged_results
    gaps = {project: sorted(ids) for project, ids in missing.items() if ids}
    assert gaps == {}
