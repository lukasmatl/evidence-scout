import pytest

from code_scout.core.errors import GitChangeError
from review_scout.planning.selection import select

from ..runtime.test_baseline import repo as repo


def test_staged(repo):
    root, git, _ = repo
    assert not select(root, staged=True).changes.files
    source = root / "a.ts"
    source.write_text("fixed\n")
    git("add", ".")
    index = root / ".git/index"
    before = index.read_bytes()
    source.write_text("broken")
    (root / "extra.ts").touch()
    frozen = select(root, staged=True)
    assert frozen.changes.comparison.old.kind == "empty_tree"
    assert frozen.index == (("a.ts", "100644", git("rev-parse", ":a.ts").strip()),)
    (change,) = frozen.changes.files
    assert git("cat-file", "blob", change.new_blob) == "fixed\n"
    assert index.read_bytes() == before
    git("add", ".")
    with pytest.raises(GitChangeError, match="selection changed"):
        frozen.recheck(root)


def test_base(repo):
    root, git, _ = repo
    git("commit", "--allow-empty", "-qm", "start")
    git("branch", "start")
    source = root / "a.ts"
    source.write_text("committed")
    git("add", ".")
    git("commit", "-qm", "change")
    frozen = select(root, base_ref="start")
    comparison = frozen.changes.comparison
    assert (
        comparison.old.commit
        == comparison.resolved_base_commit
        == git("rev-parse", "start").strip()
    )
    assert comparison.new.commit == git("rev-parse", "HEAD").strip()
    source.write_text("dirty")
    git("add", ".")
    source.write_text("overlay")
    frozen.recheck(root)
    assert not select(root, base_ref="HEAD").changes.files
    with pytest.raises(GitChangeError, match="invalid"):
        select(root, base_ref="missing")
    git("branch", "-f", "start", "HEAD")
    with pytest.raises(GitChangeError, match="selection changed"):
        frozen.recheck(root)


def test_unmerged(repo):
    root, git, _ = repo
    source = root / "a.ts"
    source.write_text("one")
    git("add", ".")
    git("commit", "-qm", "one")
    source.write_text("two")
    git("commit", "-qam", "two")
    source.write_text("three")
    git("add", ".")
    tree = git("write-tree").strip()
    git("read-tree", "HEAD")
    git("read-tree", "-i", "-m", "HEAD~1", "HEAD", tree)
    with pytest.raises(GitChangeError, match="unmerged"):
        select(root, staged=True)
