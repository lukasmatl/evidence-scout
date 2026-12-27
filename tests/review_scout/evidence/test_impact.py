from unittest.mock import patch

import pytest

from code_scout.core.errors import GitChangeError
from code_scout.impact.report import generate_impact_report
from review_scout.planning.impact import inspect_impact
from tests.code_scout.impact.test_impact_report import _seed_cited_index, _status

from ..runtime.test_baseline import repo as repo


def test_optional(repo):
    root, git, _ = repo
    git("commit", "--allow-empty", "-qm", "start")
    assert not inspect_impact(root, staged=True).selection.changes.files
    with pytest.raises(GitChangeError):
        inspect_impact(root, base_ref="missing")
    (root / "a.ts").write_text("export const a=1")
    git("add", ".")
    result = inspect_impact(root, staged=True)
    assert result.selection.changes.files and result.dependencies == "unknown"
    assert result.gaps == ("index_unavailable",)


@pytest.mark.parametrize("state", ["fresh", "stale"])
def test_graph(repo, state):
    root, git, _ = repo
    source = root / "changed.py"
    source.write_text("def changed():\n    return 1\n")
    (root / "caller.py").write_text("def caller():\n    return changed()\n")
    git("add", ".")
    git("commit", "-qm", "initial")
    source.write_text("def changed():\n    return 2\n")
    git("add", ".")
    _seed_cited_index(root, source.read_text())
    with (
        patch(
            "code_scout.impact.report.workspace_status",
            return_value=_status(root, state),
        ),
        patch(
            "review_scout.planning.impact.generate_impact_report",
            wraps=generate_impact_report,
        ) as call,
    ):
        result = inspect_impact(root, staged=True)
    call.assert_called_once()
    if state == "fresh":
        assert result.report.selection is result.selection.changes
        assert result.report.to_dict()["paths"]
    else:
        assert result.report is None and result.dependencies == "unknown"


def test_unresolved(repo):
    from dataclasses import replace

    from code_scout.impact.mapping import CoverageGap

    root, git, _ = repo
    (root / "changed.py").write_text("def changed():\n    return 2\n")
    git("add", ".")
    _seed_cited_index(root, (root / "changed.py").read_text())
    with patch(
        "code_scout.impact.report.workspace_status", return_value=_status(root, "fresh")
    ):
        report = generate_impact_report(root, staged=True)
    gap = CoverageGap("unresolved", "Missing target", "workspace", "changed.py")
    impact = replace(report.impact, coverage_gaps=(gap,))
    with patch(
        "review_scout.planning.impact.generate_impact_report",
        return_value=replace(report, impact=impact),
    ):
        result = inspect_impact(root, staged=True)
    assert result.dependencies == "unknown"
    assert "unresolved" in result.gaps
