from code_scout.workspace.repo_metadata import repository_metadata


def test_sources(tmp_path):
    (tmp_path / "pyproject.toml").write_text('[project]\ndescription="First"')
    (tmp_path / "package.json").write_text('{"description":"Second"}')
    (tmp_path / "README.md").write_text(
        "# Title\n" + "[![CI](image)](link)\n" * 20 + "Third\nline\n\nMore"
    )
    child = tmp_path / "child"
    child.mkdir()
    (child / "package.json").write_text('{"description":"Nested"}')
    (child / "index.ts").touch()
    result = repository_metadata(tmp_path)
    assert result["source"] == "live"
    assert result["purpose"] == "First"
    assert result["conflict"]
    a, b, c = result["descriptions"]
    assert a["key"] == "project.description"
    assert b["key"] == "description"
    assert c == {"path": "README.md", "lines": [22, 23], "value": "Third line"}
    assert result["languages"] == ["JavaScript", "Python", "TypeScript"]
    assert result["extensions"] == {".ts": 1}


def test_unknown(tmp_path):
    assert repository_metadata(tmp_path)["purpose"] == "unknown"
    (tmp_path / "package.json").write_text("{}")
    assert repository_metadata(tmp_path)["descriptions"] == []
    (tmp_path / "package.json").write_text("{")
    (tmp_path / "pyproject.toml").write_text("[")
    assert len(repository_metadata(tmp_path)["limitations"]) == 2
    (tmp_path / "README.md").write_text("# Title\n![badge](url)\n\nPurpose")
    assert repository_metadata(tmp_path)["purpose"] == "Purpose"


def test_escape(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (tmp_path / "outside.py").write_text("private")
    (root / "README.md").symlink_to(tmp_path / "outside.py")
    (root / "dir").symlink_to(tmp_path)
    result = repository_metadata(root)
    assert result["limitations"]
    assert result["purpose"] == "unknown"
    assert result["languages"] == ["unknown"]
