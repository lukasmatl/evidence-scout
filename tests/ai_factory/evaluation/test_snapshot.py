import os

import pytest

from ai_factory.equip.evaluate import Target, resolve_targets
from ai_factory.evaluation.snapshot import stage


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    return tmp_path


def test_directory(workspace):
    def make(parent, order):
        root = workspace / parent / "same"
        (root / "assets").mkdir(parents=True)
        for key in order:
            (root / key).write_bytes(b"\x00data")
        return resolve_targets(workspace, path=root)[0]

    keys = ["SKILL.md", "assets/run"]
    first = make("one", keys)
    second = make("two", reversed(keys))
    asset = first.source / keys[1]
    with pytest.raises(KeyboardInterrupt), stage(first, workspace) as a:
        with stage(second, workspace) as b:
            assert a.skill.name == b.skill.name == "same"
            assert a.skill != b.skill
            assert a.snapshot.content_digest == b.snapshot.content_digest
            assert a.snapshot.file_count == 2
            assert a.output != a.cwd
            for directory in (a.output, a.cwd):
                assert not directory.is_relative_to(a.skill)
                (directory / "report").touch()
            asset.write_bytes(b"other")
            assert (a.skill / keys[1]).read_bytes() == b"\x00data"
            with stage(first, workspace) as edited:
                assert edited.snapshot != a.snapshot
            asset.chmod(0o755)
            with stage(first, workspace) as executable:
                assert executable.snapshot != edited.snapshot
                assert (executable.skill / keys[1]).stat().st_mode & 0o777 == 0o755
        assert not b.skill.exists()
        raise KeyboardInterrupt
    assert not a.skill.parents[1].exists()
    assert sorted(p.name for p in first.source.rglob("*")) == [
        "SKILL.md",
        "assets",
        "run",
    ]


def test_unsafe(workspace):
    root = workspace / "skill"
    root.mkdir()
    (root / "SKILL.md").touch()
    alias = workspace / "alias"
    alias.symlink_to(root)
    with pytest.raises(ValueError):
        resolve_targets(workspace, path=alias)
    for path in (workspace, alias):
        with (
            pytest.raises(ValueError),
            stage(Target("test", "skill", "external", path), workspace),
        ):
            pytest.fail()
    target = resolve_targets(workspace, path=root)[0]
    link = root / "unsafe"
    link.symlink_to(workspace)
    with pytest.raises(ValueError), stage(target, workspace):
        pytest.fail()
    link.unlink()
    os.mkfifo(link)
    with pytest.raises(ValueError), stage(target, workspace):
        pytest.fail()


def test_images(workspace):
    target = Target("bundled", "demo", "bundled", files={"assets/x": (b"x", 0o755)})
    with stage(target, workspace) as staged:
        assert (staged.skill / "assets/x").read_bytes() == b"x"
    for key in ("../escape", "/absolute", "a/../../escape", "."):
        target.files[key] = (b"", 0o644)
        with pytest.raises(ValueError), stage(target, workspace):
            pytest.fail()
        del target.files[key]
