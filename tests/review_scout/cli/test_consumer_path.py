import pytest

from code_scout.impact.report import generate_impact_report
from code_scout.pipeline.scan import scan_workspace

from ..runtime.test_baseline import repo as repo
from ..runtime.test_baseline import stage_case


@pytest.mark.parametrize(
    "source, expected",
    [
        (None, True),
        ("ambiguous", False),
        ("unrelated", False),
        ("import { price as cost } from './pricing';\ncost(45)", True),
        ("// import { price } from './pricing';\nprice(45)", False),
        ("import { price } from './missing';\nprice(45)", False),
    ],
)
def test_path(repo, source, expected):
    root, git, _ = repo
    _, template, before, after, diagnostic = stage_case(repo, "T3")
    (root / ".evidence-scout/code-scout").mkdir(parents=True)
    (root / ".evidence-scout/code-scout/config.yaml").write_text(
        "workspace:\n  id: workspace\n  name: Test\n"
        "repositories:\n  - id: workspace\n    path: .\n"
    )
    if source in ("ambiguous", "unrelated"):
        other = "pricing/index.ts" if source == "ambiguous" else "other.ts"
        (root / other).parent.mkdir(exist_ok=True)
        (root / other).write_text(template % before)
        git("add", other)
        git("commit", "-qm", "add alternate", "--", other)
        source = (
            None
            if source == "ambiguous"
            else "import { price } from './other';\nprice(45)"
        )
    if source:
        (root / "index.ts").write_text(source)
        git("add", "index.ts")
    scan_workspace(str(root))
    impact = generate_impact_report(root, staged=True).to_dict()
    paths = [p for p in impact["paths"] if p["affected_entity"]["path"] == "index.ts"]
    assert bool(paths) == expected
    if expected:
        assert [c["start_line"] for c in paths[0]["citations"]] == [1, 1, 2]
