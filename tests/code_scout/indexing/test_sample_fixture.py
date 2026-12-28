from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from code_scout.exporters.output_graph import load_okf_graph
from code_scout.extractors.treesitter import load_grammar
from code_scout.pipeline.scan import scan_workspace
from code_scout.storage import database_path, graph_summary_counts, open_storage
from code_scout.workspace.config import create_workspace_config
from tests.code_scout.project_fixtures import materialize_project, typescript_monorepo


def test_sample_typescript_monorepo_fixture_exercises_mvp_stack(tmp_path) -> None:
    workspace_path = tmp_path / "workspace"
    typescript_monorepo(workspace_path, configured=True)

    result = scan_workspace(
        str(workspace_path),
        created_at=datetime(2026, 6, 20, 10, 0, tzinfo=UTC),
    )

    assert result.warnings == ()
    assert result.counts.files == 13
    assert result.counts.package_files == 5
    assert result.counts.repositories_detected == 1
    typescript_available = load_grammar("TypeScript").available
    assert result.counts.services == (1 if typescript_available else 0)
    assert result.counts.decisions == 1
    assert result.counts.contracts == (3 if typescript_available else 2)
    assert result.counts.symbols == (6 if typescript_available else 0)
    assert result.counts.concepts >= 4

    connection = sqlite3.connect(database_path(workspace_path))
    connection.row_factory = sqlite3.Row

    repository = connection.execute(
        "SELECT id, language_hints_json, framework_hints_json FROM repositories"
    ).fetchone()
    contracts = {
        row["id"]: row
        for row in connection.execute(
            """
            SELECT id, method, path, operation_id, request_dtos_json,
                   response_dtos_json, evidence_json
            FROM contracts
            ORDER BY id
            """
        ).fetchall()
    }
    symbols = {
        (row["name"], row["kind"])
        for row in connection.execute(
            "SELECT name, kind FROM symbols ORDER BY name, kind"
        ).fetchall()
    }
    decisions = connection.execute(
        "SELECT id, title, status, path FROM decisions"
    ).fetchall()
    connection.close()

    assert repository["id"] == "sample"
    assert json.loads(repository["language_hints_json"]) == [
        "JSON",
        "Markdown",
        "TypeScript",
        "YAML",
    ]
    assert json.loads(repository["framework_hints_json"]) == [
        "NestJS",
        "Next.js",
        "turbo",
    ]
    assert {
        "contract:sample:http:get:users",
        "contract:sample:http:get:users-id",
    }.issubset(contracts)
    assert contracts["contract:sample:http:get:users"]["path"] == "/users"
    assert contracts["contract:sample:http:get:users"]["operation_id"] == "listUsers"
    user_contract_evidence = json.loads(
        contracts["contract:sample:http:get:users-id"]["evidence_json"]
    )
    assert {item["extractor_name"] for item in user_contract_evidence} == {"openapi"}
    assert json.loads(
        contracts["contract:sample:http:get:users-id"]["response_dtos_json"]
    ) == ["User"]
    if typescript_available:
        assert symbols == {
            ("UsersController", "class"),
            ("UsersModule", "class"),
            ("UserDto", "interface"),
            ("UsersService", "class"),
            ("GET", "function"),
            ("UsersPage", "function"),
        }
        assert contracts["contract:sample:http:get:api-users"]["path"] == "/api/users"
    else:
        assert symbols == set()
    assert [dict(row) for row in decisions] == [
        {
            "id": "decision:sample:docs/adr/0001-use-modular-monorepo.md",
            "title": "Use a modular TypeScript monorepo",
            "status": "accepted",
            "path": "docs/adr/0001-use-modular-monorepo.md",
        }
    ]


def test_generated_okf_fixture_preserves_export_gap(tmp_path: Path) -> None:
    workspace = materialize_project("okf-export-gaps", tmp_path / "workspace")
    create_workspace_config(workspace)
    result = scan_workspace(str(workspace))
    assert result.warnings == ()
    assert result.counts.package_files == 2

    with open_storage(workspace) as connection:
        counts = graph_summary_counts(connection)
    typescript_available = load_grammar("TypeScript").available
    assert counts == {
        "files": 10,
        "symbols": 5 if typescript_available else 2,
        "services": 1,
        "contracts": 2,
        "concepts": 3,
        "decisions": 0,
        "edges": 17 if typescript_available else 14,
    }
    graph = load_okf_graph(workspace)
    assert len(graph.files) == counts["files"]
    assert len(graph.edges) == counts["edges"]
    assert graph.symbols == ()
    assert any(edge["target_type"] == "symbol" for edge in graph.edges)
    assert {(contract["method"], contract["path"]) for contract in graph.contracts} == {
        ("POST", "/api/flight-plans/optimize"),
        ("GET", "/vendor/slots"),
    }
    assert {
        "frontend/src/api/flightPlans.ts",
        "backend/src/FlightPlan.Api/Controllers/FlightPlansController.cs",
        "external/openapi/vendor-flight-plan.json",
    } <= {file["path"] for file in graph.files}
    assert any(
        edge["relation_type"] == "consumes" and "flightPlans.ts" in edge["source_id"]
        for edge in graph.edges
    )
    assert len(graph.warnings) == 2
    assert {
        path.relative_to(workspace).as_posix()
        for path in (workspace / ".evidence-scout/code-scout").rglob("*")
        if path.is_file()
    } == {
        ".evidence-scout/code-scout/config.yaml",
        ".evidence-scout/code-scout/code-scout.db",
    }
