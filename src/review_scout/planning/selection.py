"""Freeze Git inputs and revalidate before rendering."""

from dataclasses import dataclass
from pathlib import Path

from code_scout.core.errors import GitChangeError
from code_scout.impact.git import GitChangeSelection, _git_output, collect_git_changes


@dataclass(frozen=True)
class Selection:
    changes: GitChangeSelection
    index: tuple[tuple[str, str, str], ...] | None

    def recheck(self, workspace: Path) -> None:
        comparison = self.changes.comparison
        current = select(
            workspace,
            staged=self.index is not None,
            base_ref=comparison.requested_base_ref,
        )
        if current != self:
            _race()


def _race() -> None:
    raise GitChangeError(
        "Incomplete review: Git selection changed.", "Repeat with stable inputs."
    )


def _index(root: Path) -> tuple[tuple[str, str, str], ...]:
    data = _git_output(
        root,
        ["ls-files", "--stage", "-z"],
        failure="Cannot read index.",
        hint="Check repository access.",
    )
    entries = []
    for record in data.split(b"\0"):
        if record:
            header, path = record.split(b"\t", 1)
            mode, blob, stage = header.decode("ascii").split()
            if stage != "0":
                raise GitChangeError("Unmerged index entries.", "Resolve conflicts.")
            entries.append((path.decode(), mode, blob))
    return tuple(sorted(entries))


def select(
    workspace: Path, *, staged: bool = False, base_ref: str | None = None
) -> Selection:
    def read() -> GitChangeSelection:
        return collect_git_changes(workspace, staged=staged, base_ref=base_ref)

    first = read()
    if not staged:
        return Selection(first, None)
    root = Path(first.repository.root)
    index = _index(root)
    if read() != first or _index(root) != index:
        _race()
    return Selection(first, index)
