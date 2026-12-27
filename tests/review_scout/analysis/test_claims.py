import json
from dataclasses import asdict

import pytest

from review_scout.findings.claims import validate_claims
from review_scout.findings.observations import review_git
from review_scout.planning.bundles import plan_git
from review_scout.planning.impact import inspect_impact

from ..runtime.test_baseline import repo as repo
from ..runtime.test_baseline import stage_case
from .test_observations import retained


def lead(name, ref):
    return dict(
        id=name,
        behavior="missing property",
        trigger="45 minutes",
        consequence="undefined",
        next="compare baseline",
        refs=[ref],
    )


def apply(root, report, claims, selection=None):
    path = root / "claims.json"
    path.write_text(
        json.dumps(
            dict(schema="review-claims/1", scope=report["scope"]["id"], claims=claims)
        )
    )
    return validate_claims(report, root, path, selection)


def test_t8(repo):
    root, git, _ = repo
    *_, diagnostic = stage_case(repo, "T3")
    view = inspect_impact(root, staged=True)
    selection = view.selection
    changes = selection.changes
    check = dict(
        selection=dict(
            repo=changes.repository.id,
            comparison=asdict(changes.comparison),
            index=selection.index,
        ),
        producer="pricing.ts",
        consumer="index.ts",
        expectation=diagnostic,
    )
    plan = plan_git(view, checks=[check])
    report = review_git(plan)
    ref = dict(
        id=next(iter(plan["evidence"])),
        repo=changes.repository.id,
        path="index.ts",
        side="new",
        start=2,
        end=2,
        quote=git("show", ":index.ts").splitlines(True)[1],
    )
    (root / "index.ts").write_text("dirty")
    key, item = next((k, v) for k, v in plan["changes"].items() if v["side"] == "new")
    start, end = item["range"]
    source = dict(
        ref,
        id=key,
        path="pricing.ts",
        start=start,
        end=end,
        quote="".join(git("show", ":pricing.ts").splitlines(True)[start - 1 : end]),
    )
    invalid = [
        dict(ref, **patch)
        for patch in [
            dict(repo="other"),
            dict(side="old"),
            dict(path="./index.ts"),
            dict(end=999),
            dict(quote="PRIVATE"),
            dict(id="unknown"),
            dict(id=key),
            dict(start=True),
        ]
    ]
    result = apply(
        root,
        report,
        [
            lead("consumer", ref),
            lead("producer", source),
            *[lead(str(i), r) for i, r in enumerate(invalid)],
            dict(lead("log", ref), log="PRIVATE"),
        ],
        selection,
    )
    assert result["status"] == "incomplete"
    assert result["observations"] == report["observations"]
    assert [f["id"] for f in result["findings"]] == ["consumer", "producer"]
    assert [r["id"] for r in result["rejected"]] == [
        str(i) for i in range(len(invalid))
    ] + ["log"]
    assert "PRIVATE" not in json.dumps(result)


def test_gate(tmp_path):
    report = retained(("test", "FAIL", 1))
    claim = lead("one", dict(id=report["observations"][0]["ref"]))
    assert apply(tmp_path, report, [claim])["findings"] == [dict(claim, kind="lead")]
    assert (
        apply(
            tmp_path,
            report,
            [dict(claim, verdict="confirmed"), lead("two", dict(id="test"))],
        )["findings"]
        == []
    )
    for claims in [[claim, claim], [{}], [dict(claim, next="")]]:
        with pytest.raises(ValueError):
            apply(tmp_path, report, claims)


def test_manifest(tmp_path):
    report = retained(("test", "FAIL", 1))
    path = tmp_path / "claims.json"
    for data in [
        '{"schema":"review-claims/1","scope":"foreign","claims":[]}',
        '{"schema":"review-claims/2","scope":"foreign","claims":[]}',
        " " * 65537,
    ]:
        path.write_text(data)
        with pytest.raises(ValueError):
            validate_claims(report, tmp_path, path)
