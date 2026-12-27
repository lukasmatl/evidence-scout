"""Group validated proposals within one candidate without inferring verdicts."""

import json

from review_scout.planning.identity import identity


def group_leads(report, claims):
    scope = report["scope"]
    records = {e["id"]: e["native"] for e in report["evidence"]}
    groups = {}
    for claim in sorted(claims, key=lambda item: item["id"]):
        anchor = claim["refs"][0]
        refs = {json.dumps(ref, sort_keys=True): ref for ref in claim["refs"]}
        claim["refs"] = [refs[key] for key in sorted(refs)]
        location = {k: v for k, v in anchor.items() if k != "quote"}
        if "path" in location:
            del location["id"]
        key = identity(
            "finding",
            dict(
                scope=scope["id"],
                location=location,
                criterion=claim.get("criterion"),
                behavior=" ".join(claim["behavior"].split()),
            ),
        )
        groups.setdefault(key, []).append(claim)

    findings = []
    for key, proposals in groups.items():
        lead = proposals[0].copy()
        refs = {json.dumps(r, sort_keys=True): r for p in proposals for r in p["refs"]}
        lead["refs"] = [refs[k] for k in sorted(refs)]
        if len(proposals) > 1:
            lead.update(id=key, proposals=proposals)
        fingerprints = sorted(
            {
                records[r["id"]]["failure_fingerprint"]
                for r in lead["refs"]
                if records[r["id"]].get("failure_fingerprint")
            }
        )
        if fingerprints:
            lead.update(
                failure_fingerprints=fingerprints,
                candidate=scope.get("candidate_digest", scope["id"]),
            )
        findings.append(lead)
    return findings
