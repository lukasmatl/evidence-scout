import pytest

from review_scout.planning.excerpts import excerpt
from review_scout.planning.selection import select

from ..runtime.test_baseline import repo as repo


def test_t1_and_delete(repo):
    root, git, _ = repo
    (root / "a.ts").write_bytes(b"a\r\nb\n")
    git("add", ".")
    git("commit", "-qm", "initial")
    git("mv", "a.ts", "b.ts")
    (root / "b.ts").write_text("dirty")
    (change,) = select(root, staged=True).changes.files
    assert excerpt(root, change, "old", 1, 2)["path"] == "a.ts"
    assert excerpt(root, change, "new", 1, 2)["quote"] == "a\r\nb\n"
    for bounds in [(0, 1), (2, 1), (1, 3)]:
        with pytest.raises(ValueError, match="range"):
            excerpt(root, change, "new", *bounds)
    git("rm", "-f", "b.ts")
    (deletion,) = select(root, staged=True).changes.files
    assert excerpt(root, deletion, "old", 2, 2)["quote"] == "b\n"


def test_exclusions(repo):
    root, git, _ = repo
    (root / ".gitignore").write_text("ignored.ts\n")
    (root / "link.ts").symlink_to("../outside")
    cases = {
        "ignored.ts": "ignored",
        "secret.ts": "secret",
        "file.js": "language",
        "binary.ts": "binary",
        "link.ts": "symlink",
        "config.ts": "secret",
    }
    for path in cases:
        if path != "link.ts":
            (root / path).write_bytes(b"\0" if path == "binary.ts" else b'token="fake"')
    git("add", "-f", ".")
    for change in select(root, staged=True).changes.files:
        if change.new_path in cases:
            with pytest.raises(ValueError, match=cases.pop(change.new_path)):
                excerpt(root, change, "new", 1, 1)
    assert not cases
