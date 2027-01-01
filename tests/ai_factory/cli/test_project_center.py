import pytest

from ai_factory.commands.centers import project_paths


@pytest.mark.parametrize("layout", ["standalone", "shared", "sibling"])
def test_project_center(tmp_path, monkeypatch, layout):
    monkeypatch.setenv("HOME", str(tmp_path))
    project = tmp_path.resolve() / "project"
    package = project / "packages/app"
    package.mkdir(parents=True)
    (project / ".git").mkdir()
    root = project if layout == "standalone" else project.parent
    center = root / ".evidence-scout/factory"
    if layout == "shared":
        center.mkdir(parents=True)
        (center / "workspace.json").write_text('{"repositories":[{"path":"project"}]}')
    if layout == "sibling":
        center = root / "center"
        center.mkdir()
        for name in ("factory.yaml", "workspace.json"):
            (center / name).touch()
        assert project_paths(center) == (root, center)
        root = project
        center = project / ".evidence-scout/factory"
    for cwd in (project, package):
        monkeypatch.chdir(cwd)
        assert project_paths() == (root, center)
    assert not (package / ".evidence-scout").exists()


def test_nested_commands(tmp_path, monkeypatch, capsys):
    import json

    from ai_factory.commands.cli import main
    from ai_factory.commands.options import parse_invocation

    monkeypatch.setenv("HOME", str(tmp_path))
    root = tmp_path.resolve() / "repo"
    (root / ".git").mkdir(parents=True)
    package = root / "package"
    package.mkdir()
    monkeypatch.chdir(package)
    center = root / ".evidence-scout/factory"
    for args in (
        ["status"],
        ["doctor", "--offline"],
        ["equip", "plan", "--profile", "site-ts"],
    ):
        assert parse_invocation(args).values["workspace"] == str(center)
    assert main(["setup", "--all", "--dry-run", "--json"]) == 0
    preview = json.loads(capsys.readouterr().out)
    assert preview["repositoryScope"] == str(root)
    assert preview["tools"][0]["path"] == str(center)
    assert not center.parent.exists()


def test_unrelated_shared_center(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "repo"
    (root / ".git").mkdir(parents=True)
    shared = root.parent / ".evidence-scout/factory"
    shared.mkdir(parents=True)
    (shared / "workspace.json").write_text('{"repositories":[{"path":"other"}]}')
    monkeypatch.chdir(root)
    assert project_paths() == (root, root / ".evidence-scout/factory")
