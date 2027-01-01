"""Compare finalized public evidence without inspecting the current workspace."""

import json
from collections import Counter


def load_report(path):
    def read(name):
        return json.loads((path / f"{name}.json").read_bytes())

    manifest = read("manifest")
    summary = read("summary")
    if summary["runId"] != path.name:
        raise ValueError("Mismatched run")
    records = {row["targetId"]: row for row in manifest["targets"]}
    findings = read("findings")["targets"]
    targets = {}
    for target in summary["targets"]:
        identifier = target["targetId"]
        record = records[identifier]
        identity = (target["origin"], target["skillId"], target["scope"])
        if identity in targets or identity != tuple(
            record[k] for k in ("origin", "skillId", "scope")
        ):
            raise ValueError("Ambiguous target")
        counts = Counter()
        for item in findings[identifier]:
            counts[item.get("check") or "", item["fingerprint"]] += item["count"]
        targets[identity] = {
            "tool": record["tool"],
            "scanner": record["scannerVersion"],
            "coverage": (
                target["coverage"],
                record.get("checks", {}),
                target["execution"],
            ),
            "assessed": {
                name
                for name, done in record.get("checks", {}).items()
                if done is True and target["execution"] == "complete"
            },
            "counts": counts,
        }
    return manifest["runId"], manifest["policyVersion"], targets


def compare(old, new):
    old_id, old_policy, before = old
    new_id, new_policy, after = new
    changes = {"policy"} if old_policy != new_policy else set()
    totals = dict(added=0, resolved=0, unchanged=0, unassessed=0)
    rows = []
    for identity in sorted(before.keys() | after.keys()):
        left = before.get(identity, {})
        right = after.get(identity, {})
        for field in ("tool", "scanner", "coverage"):
            if left.get(field) != right.get(field):
                changes.add(field)
        assessed = left.get("assessed", set()) & right.get("assessed", set())
        previous = left.get("counts", Counter())
        current = right.get("counts", Counter())
        origin, skill, scope = identity
        for check, fingerprint in sorted(previous.keys() | current.keys()):
            a = previous[check, fingerprint]
            b = current[check, fingerprint]
            common = min(a, b)
            excess = "resolved" if a > b else "added"
            if check not in assessed:
                excess = "unassessed"
            for status, side, count in (
                ("unchanged", "both", common),
                (excess, "old" if a > b else "new", abs(a - b)),
            ):
                if count:
                    totals[status] += count
                    rows.append(
                        dict(
                            origin=origin,
                            skillId=skill,
                            scope=scope,
                            check=check or None,
                            fingerprint=fingerprint,
                            status=status,
                            side=side,
                            count=count,
                        )
                    )
    return dict(
        oldRunId=old_id,
        newRunId=new_id,
        changes=sorted(changes),
        counts=totals,
        findings=rows,
    )
