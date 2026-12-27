"""Pack whole citations from a freshly resolved plan."""

import json
from collections import Counter

from code_scout.evidence.pack import EvidencePackLimits

from .excerpts import excerpt


def priority(record):
    if "rule" in record:
        return 1
    if record.get("gate", {}).get("result") == "fail":
        return 2
    if "edges" in record:
        return 3
    if "check" in record:
        return 4
    return 5


def budget(limits, used=0, units=0):
    return dict(
        used=used,
        max_characters=limits.max_characters,
        units=units,
        max_units=limits.max_evidence_units,
        per_file=limits.max_characters_per_file,
    )


def context(plan, bundle_id, selection=None, max_characters=16000, *, aggregate=False):
    limits = EvidencePackLimits(max_characters=max_characters)
    scope = plan["scope"]
    bundle = next(
        (
            b
            for b in plan["bundles"]
            if b["id"] == bundle_id and b["scope"] == scope["id"]
        ),
        None,
    )
    if not bundle:
        raise ValueError("foreign or stale bundle")
    if aggregate:
        bundle = dict(
            changes=sorted({k for b in plan["bundles"] for k in b["changes"]}),
            evidence=sorted({k for b in plan["bundles"] for k in b["evidence"]}),
            contract=("", "aggregate"),
        )
    files = (
        {}
        if selection is None
        else {(f.old_path, f.new_path): f for f in selection.files}
    )
    evidence, omissions = [], []
    counts = Counter()
    used = 0

    def add(key, record, size, path=None):
        nonlocal used
        if len(evidence) >= limits.max_evidence_units:
            reason = "unit limit"
        elif path and counts[path] + size > limits.max_characters_per_file:
            reason = "file limit"
        elif used + size > limits.max_characters:
            reason = "character limit"
        else:
            evidence.append(dict(id=key, **record))
            counts[path] += size
            used += size
            return
        omissions.append(dict(id=key, reason=reason))

    for key in bundle["changes"]:
        change = plan["changes"][key]
        file = files.get((change["old"], change["new"]))
        if not file or not change["range"]:
            omissions.append(dict(id=key, reason="source or range unavailable"))
            continue
        try:
            citation = excerpt(
                selection.repository.root, file, change["side"], *change["range"]
            )
        except (ValueError, OSError) as error:
            omissions.append(
                dict(
                    id=key,
                    reason=str(error)
                    if isinstance(error, ValueError)
                    else "source unavailable",
                )
            )
            continue
        add(
            key,
            dict(repo=change["repo"], **citation),
            len(citation["quote"]),
            citation["path"],
        )
    records = plan["evidence"]
    for key in sorted(bundle["evidence"], key=lambda k: (priority(records[k]), k)):
        record = records[key]
        add(key, record, len(json.dumps(record, ensure_ascii=False, sort_keys=True)))
    gaps = list(plan["unresolved_edges"])
    if bundle["contract"][1] == "member":
        gaps.append("No retained source snapshot")
    complete = bool(evidence) and not plan["unresolved_edges"]
    return dict(
        schema="review-context/1",
        scope=scope,
        bundle_id=bundle_id,
        evidence=evidence,
        budget=budget(limits, used, len(evidence)),
        omissions=omissions,
        status="complete" if complete else "incomplete",
        coverage=dict(
            required="complete" if complete else "unknown", dependencies="unknown"
        ),
        limitations=gaps if evidence else gaps + ["No usable evidence"],
    )
