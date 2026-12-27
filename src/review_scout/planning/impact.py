"""Join a frozen Git comparison to current impact citations."""

from dataclasses import dataclass
from pathlib import Path

from code_scout.core.errors import CodeScoutError
from code_scout.impact.git import _resolve_repository, read_selected_blob
from code_scout.impact.report import ImpactReport, generate_impact_report

from .selection import Selection, _index, _race, select


@dataclass(frozen=True)
class ReviewImpact:
    selection: Selection
    report: ImpactReport | None
    dependencies: str
    gaps: tuple[str, ...]


def inspect_impact(
    workspace: Path, *, staged: bool = False, base_ref: str | None = None
) -> ReviewImpact:
    options = dict(staged=staged, base_ref=base_ref)
    _, root = _resolve_repository(workspace)
    index = _index(root) if staged else None
    try:
        report = generate_impact_report(workspace, **options)
    except CodeScoutError as error:
        if not str(error).startswith(
            "The code-scout index is unavailable for impact analysis"
        ):
            raise
        selection = select(workspace, **options)
        report = None
    else:
        selection = Selection(report.selection, index)
    if selection.index != index:
        _race()
    for change in selection.changes.files:
        for side in ("old", "new"):
            if getattr(change, f"{side}_mode") in ("100644", "100755"):
                read_selected_blob(root, change, side)
    selection.recheck(workspace)
    if report is None:
        return ReviewImpact(selection, None, "unknown", ("index_unavailable",))
    freshness = report.status.freshness.get("state", "unknown")
    if freshness != "fresh":
        return ReviewImpact(selection, None, "unknown", (f"graph_{freshness}",))
    gaps = set()
    for result in (report.seeds, report.impact):
        if result:
            gaps.update(gap.code for gap in result.coverage_gaps)
    if report.impact and report.impact.truncated:
        gaps.add("truncated")
    return ReviewImpact(
        selection, report, "unknown" if gaps else "complete", tuple(sorted(gaps))
    )
