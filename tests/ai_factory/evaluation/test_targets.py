import pytest

from ai_factory.equip import evaluate


@pytest.fixture
def project(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(home)
    root = tmp_path / "project"
    root.mkdir()
    return root


def install(path):
    path.mkdir(parents=True)
    (path / "SKILL.md").touch()


def test_selection(project):
    install(project.parent / "home/.agents/skills/a")
    with pytest.raises(ValueError):
        evaluate.resolve_targets(project)
    skills = project / ".agents/skills"
    for name in ("b", "a"):
        install(skills / name)
    (skills / "invalid/SKILL.md").mkdir(parents=True)
    assert [t.logical_id for t in evaluate.resolve_targets(project)] == ["a", "b"]
    assert evaluate.resolve_targets(project, skill="a")[0].source == skills / "a"
    with pytest.raises(ValueError):
        evaluate.resolve_targets(project, skill="A")


def test_external(project):
    path = project.parent / "my skill"
    install(path)
    targets = evaluate.resolve_targets(project, path="../my skill")
    assert targets == evaluate.resolve_targets(project, path=path)
    assert targets[0].logical_id == path.name
    assert str(path) not in repr(targets)
    with pytest.raises(ValueError):
        evaluate.resolve_targets(project, path=project)


def test_discovery(project, monkeypatch):
    rows = [dict(id="a", origin=str(project / name)) for name in ("one/a", "two/a")]
    monkeypatch.setattr(evaluate, "scan_project", lambda *_: rows)
    with pytest.raises(ValueError, match="one/a, two/a") as exc:
        evaluate.resolve_targets(project, skill="a")
    assert str(project) not in str(exc.value)
    rows.append(dict(error="discovery failed"))
    with pytest.raises(ValueError, match="discovery failed"):
        evaluate.resolve_targets(project)
