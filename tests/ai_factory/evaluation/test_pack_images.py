import pytest

from ai_factory.equip import pack_images
from ai_factory.equip.evaluate import resolve_targets
from ai_factory.equip.install_skills import install_skills
from ai_factory.resources.asset_store import AssetError


@pytest.mark.parametrize("pack", ["engineering", "code_scout", "all"])
def test_images(tmp_path, monkeypatch, pack):
    monkeypatch.setenv("HOME", str(tmp_path))
    targets = resolve_targets(tmp_path, pack=pack)
    assert not list(tmp_path.iterdir())
    errors, result = install_skills(dict(workspace=tmp_path, scope="project", pack=pack))
    assert not errors
    assert [t.logical_id for t in targets] == sorted(result["skills"])
    for target in targets:
        root = tmp_path / ".agents" / "skills" / target.logical_id
        assert target.files == {
            str(p.relative_to(root)): (p.read_bytes(), p.stat().st_mode & 0o777)
            for p in root.rglob("*") if p.is_file()
        }


def test_failures(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    with pytest.raises(ValueError, match="Unknown pack bad.*all.*engineering"):
        resolve_targets(tmp_path, pack="bad")
    monkeypatch.setattr(pack_images, "closure", lambda rows, seeds: [])
    with pytest.raises(ValueError, match="Empty selection"):
        resolve_targets(tmp_path, pack="all")

    def fail():
        raise AssetError("verification failed", "manifest")

    monkeypatch.setattr(pack_images, "verify_assets", fail)
    with pytest.raises(AssetError):
        resolve_targets(tmp_path, pack="all")
    assert install_skills(dict(workspace=tmp_path, pack="all"))[0]
    assert not list(tmp_path.iterdir())
