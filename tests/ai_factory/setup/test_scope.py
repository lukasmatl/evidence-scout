import base64
import json
import subprocess
from pathlib import Path

import pytest

from ai_factory.initialization.scaffold_files import ScaffoldFiles
from ai_factory.utils.scope import (
    Boundaries,
    ScopeError,
    digest,
    relative,
    roots,
    validate_destination,
)
from ai_factory.utils.serialization import canonical, encode

BASELINE = Path(__file__).parents[1] / "fixtures" / "baseline"


@pytest.mark.parametrize(
    "path",
    [
        "../outside",
        "/absolute",
        "a//b",
        "a/./b",
        "a/../b",
        "a\\b",
        "a\0b",
        "/".join(["a"] * 33),
    ],
)
def test_unsafe_path(path):
    with pytest.raises(ScopeError, match="workspace-relative"):
        relative(path)


def test_scope_and_non_overlap(tmp_path):
    workspace = tmp_path.resolve()
    repo = workspace / "nested" / "app with spaces"
    (repo / ".git").mkdir(parents=True)
    with Boundaries() as stack:
        (selected,) = roots(
            stack,
            workspace,
            ["nested/app with spaces"],
            ("nested/app with spaces/generated",),
        )
        assert selected.root.path == repo
        assert selected.binding == digest(str(repo))
        assert selected.exclusions == [("generated",)]
        for path in ["missing", "nested"]:
            with pytest.raises(ScopeError):
                roots(stack, workspace, [path])
    validate_destination("center", ["nested/app with spaces"])
    for path in [".", "center", "center/app"]:
        with pytest.raises(ScopeError, match="separate"):
            validate_destination("center", [path])


def test_symlink_and_parent_substitution(tmp_path):
    workspace = tmp_path.resolve()
    (workspace / "app").mkdir()
    (workspace / "outside").mkdir()
    (workspace / "outside" / "secret").write_bytes(b"untouched")
    (workspace / "app" / "link").symlink_to(workspace / "outside")
    with Boundaries() as stack:
        root = stack.open_workspace(workspace)
        app = stack.directory(root, "app")
        with pytest.raises(ScopeError):
            stack.directory(app, "link")
        with pytest.raises(ScopeError):
            stack.file_image(root, "app/link/secret")
        (workspace / "app").rename(workspace / "old")
        (workspace / "app").symlink_to(workspace / "outside")
        with pytest.raises(ScopeError, match="boundary changed"):
            app.write_new("secret", b"bad")
        assert (workspace / "outside" / "secret").read_bytes() == b"untouched"


def test_file_images_and_dirty_repository(tmp_path):
    repo = tmp_path.resolve()

    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args])

    git("init", "-q")
    tracked = repo / "tracked"
    tracked.write_bytes(b"original")
    git("add", "tracked")
    tracked.write_bytes(b"dirty")
    (repo / "untracked").write_bytes(b"user")
    tracked.chmod(0o755)
    before = git("status", "--porcelain")
    with Boundaries() as stack:
        root = stack.open_workspace(repo)
        assert stack.file_image(root, "tracked") == {
            "type": "file",
            "mode": 0o755,
            "sha256": digest(b"dirty"),
        }
        assert stack.file_image(root, "missing/nested") is None
        with pytest.raises(FileExistsError):
            root.write_new("tracked", b"overwrite")
        with pytest.raises(FileExistsError):
            root.write_new("untracked", b"overwrite")
        assert git("status", "--porcelain") == before
        assert tracked.read_bytes() == b"dirty"
        assert (repo / "untracked").read_bytes() == b"user"
        tracked.write_bytes(b"changed")
        assert stack.file_image(root, "tracked")["sha256"] == digest(b"changed")


def test_scaffold_reads(tmp_path):
    root = tmp_path.resolve()
    files = ScaffoldFiles(root)
    (root / "nested").mkdir()
    (root / "nested" / "a.json").write_text('{"a":1,"a":2}')
    assert files.list("missing") == []
    assert files.list("nested") == ["a.json"]
    with pytest.raises(ValueError, match="repeats"):
        files.json("nested/a.json")
    with pytest.raises(FileNotFoundError):
        files.read("nested/missing")
    (root / "alias").symlink_to(root / "nested")
    with pytest.raises(ScopeError):
        files.read("alias/a.json")


def test_canonical_golden():
    raw = json.loads((BASELINE / "raw.json").read_text())
    plan = json.loads(raw["init-plan"]["stdout"])["plan"]
    expected = plan.pop("sha256")
    assert digest(encode(plan)) == expected
    equip = json.loads(raw["equip-plan"]["stdout"])["plan"]
    images = json.loads((BASELINE / "images.json").read_text())
    workspace = base64.b64decode(images["fresh-center"]["workspace.json"]["bytes"])
    assert encode(json.loads(workspace)) == workspace
    assert digest(workspace) == equip["workspaceSha256"]
    assert (
        digest(encode({k: v for k, v in equip.items() if k != "sha256"}))
        == (equip["sha256"])
    )
    for file in plan["files"] + plan["git"]["files"]:
        assert digest(file["content"]) == file["sha256"]
    assert canonical({"é": "😀", "a": 1.0, "x": 1e-7}) == (
        '{"a":1,"x":1e-7,"\\u00e9":"\\ud83d\\ude00"}'
    )


def test_golden_file_images(tmp_path):
    images = json.loads((BASELINE / "images.json").read_text())
    root = tmp_path.resolve()
    with Boundaries() as stack:
        directory = stack.open_workspace(root)
        for name, image in images["repository-before"].items():
            data = base64.b64decode(image["bytes"])
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            path.chmod(image["mode"])
            assert stack.file_image(directory, name) == {
                "type": "file",
                "mode": image["mode"],
                "sha256": digest(data),
            }
    assert images["repository-before"] == images["repository-after"]
