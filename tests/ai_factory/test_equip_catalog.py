import json
import socket

import pytest

from ai_factory.commands.cli import main
from ai_factory.equip import bundled
from ai_factory.equip.equip_plan import CATALOG


def test_catalog_offline(monkeypatch, capsys):
    monkeypatch.setattr(socket, "socket", lambda *args: pytest.fail("network"))
    assert main(["equip", "catalog", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    ids = [row["id"] for row in result["catalog"]]
    assert ids == sorted(set(ids))
    assert "factory-review" in ids
    assert result["writeSet"] == []


@pytest.mark.parametrize("duplicate", [True, False])
def test_bad_catalog(monkeypatch, duplicate):
    assets = bundled.verify_assets()
    data = json.loads(assets[CATALOG])
    row = data["skills"][0]
    if duplicate:
        data["skills"].append(row)
        assets[CATALOG] = json.dumps(data).encode()
    else:
        assets[row["path"].replace("SKILL.md", "skill.json")] = b"{}"
    monkeypatch.setattr(bundled, "verify_assets", lambda: assets)
    errors, skills = bundled.bundled_catalog()
    assert errors and not skills


def test_inspect(tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    project = tmp_path / "project"
    project.mkdir()
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    assert (
        main(["equip", "install", "--scope", "global", "--pack", "factory", "--json"])
        == 0
    )
    capsys.readouterr()
    args = ["equip", "inspect", "--workspace", str(project), "--json"]
    assert main(args) == 0
    rows = json.loads(capsys.readouterr().out)["installations"]
    assert any(row["reusable"] for row in rows)
    assert not list(project.iterdir())
    local = project / ".agents/skills/ai-factory"
    local.mkdir(parents=True)
    (local / "SKILL.md").write_text("custom")
    assert main(args) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["writeSet"] == []
    local_row, global_row = [
        r for r in result["installations"] if r["id"] == "ai-factory"
    ]
    assert not local_row["managed"]
    assert global_row["shadowed"] and not global_row["reusable"]


def test_incompatible_version(tmp_path, monkeypatch):
    from ai_factory.equip import inspect_skills

    home = tmp_path / "home"
    bundle = home / ".agents/skills/example"
    bundle.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    (bundle / "SKILL.md").write_text("example")
    manifest = example_manifest()
    (bundle / "skill.json").write_text(json.dumps(manifest))
    rows = {"example": dict(pack="factory", provenance=dict(version="1.0.0"))}
    monkeypatch.setattr(inspect_skills, "catalog", lambda assets: rows)
    monkeypatch.setattr(
        inspect_skills,
        "bundle_images",
        lambda *args: {"example": {"SKILL.md": b"example"}},
    )
    errors, items = inspect_skills.inspect_skills(tmp_path)
    assert not errors
    assert items[0]["version"] == "2.0.0"
    assert not items[0]["reusable"]


def test_external_manifest_integrity(tmp_path, monkeypatch):
    from hashlib import sha256

    from ai_factory.equip import inspect_skills

    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    bundle = tmp_path / ".agents/skills/external"
    bundle.mkdir(parents=True)
    metadata = example_manifest()
    raw = json.dumps(dict(metadata, id="external")).encode()
    document = b"raise RuntimeError('never execute')"
    files = {"SKILL.md": document, "skill.json": raw}
    for path, content in files.items():
        (bundle / path).write_bytes(content)
    errors, (row,) = inspect_skills.inspect_skills(tmp_path)
    assert not errors
    assert row["origin"] == str(bundle)
    assert row["metadata"]["id"] == "external"
    assert row["integrity"]["skill.json"] == sha256(raw).hexdigest()
    assert not row["reusable"]
    (bundle / "SKILL.md").write_bytes(b"modified")
    catalog = {"external": {"pack": metadata["pack"]}}
    with inspect_skills.Boundaries() as stack:
        (collision,) = inspect_skills.scan(
            stack, tmp_path, "global", {"external": files}, catalog, set()
        )
    assert "integrity" in collision["error"]
    assert not collision["reusable"]


def example_manifest():
    return dict(
        schemaVersion=1,
        id="example",
        pack="factory",
        version="2.0.0",
        title="Example",
        description="Example",
        capabilities=[],
        workflows=[],
        lifecycle=[],
        agents=[],
        applicability=dict(any=[]),
        prerequisites=dict(required=[], optional=[]),
        relationships={},
        installation=dict(scopes=["global"]),
        maintenance="low",
        risk=dict(network=False, executesCommands=False, writesFiles=False),
    )
