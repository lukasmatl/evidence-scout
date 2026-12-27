"""Validate caller leads against a freshly generated review."""

import re

from code_scout.core.errors import GitChangeError
from code_scout.impact.git import ChangedFile, _git_output
from review_scout.findings.grouping import group_leads
from review_scout.planning.excerpts import excerpt
from review_scout.planning.rules import read_manifest

FIELDS = {"id", "behavior", "trigger", "consequence", "next"}


def load_claims(root, path, scope_id):
    return parse_claims(read_manifest(root, path), scope_id)


def parse_claims(doc, scope_id):
    if (
        not isinstance(doc, dict)
        or set(doc) != {"schema", "scope", "claims"}
        or doc["schema"] != "review-claims/1"
        or doc["scope"] != scope_id
        or not isinstance(doc["claims"], list)
    ):
        raise ValueError("invalid claims envelope")
    seen = set()
    for claim in doc["claims"]:
        if (
            not isinstance(claim, dict)
            or not FIELDS <= claim.keys()
            or any(
                not isinstance(claim[k], str)
                or not claim[k].strip()
                or not claim[k].isprintable()
                for k in FIELDS
            )
            or not re.fullmatch(r"[\w.:-]{1,128}", claim["id"])
            or claim["id"] in seen
            or not isinstance(claim.get("refs"), list)
            or not claim["refs"]
        ):
            raise ValueError("invalid claim contract")
        seen.add(claim["id"])
    return doc["claims"]


def _consumer(selection, path):
    root = selection.changes.repository.root
    if selection.index is not None:
        mode, blob = next(
            (mode, blob) for name, mode, blob in selection.index if name == path
        )
    else:
        raw = _git_output(
            root,
            [
                "ls-tree",
                "-z",
                selection.changes.comparison.new.commit,
                "--",
                ":(literal)" + path,
            ],
            failure="Missing consumer",
            hint="Check selection",
        )
        header, name = raw.decode().removesuffix("\0").split("\t", 1)
        mode, kind, blob = header.split()
        if name != path or kind != "blob":
            raise ValueError
    return ChangedFile(path, path, "modified", (), (), blob, blob, mode, mode, False)


def _source(record, ref, selection):
    if selection is None or ref.keys() != {
        "id",
        "repo",
        "path",
        "side",
        "start",
        "end",
        "quote",
    }:
        return False
    git = selection.changes
    if ref["repo"] != git.repository.id:
        return False
    side, path = ref["side"], ref["path"]
    start, end = ref["start"], ref["end"]
    if type(start) is not int or type(end) is not int:
        return False
    if "range" in record:
        span = record["range"]
        if (
            record["excluded"]
            or side != record["side"]
            or not span
            or not span[0] <= start <= end <= span[1]
            or record[side] != path
        ):
            return False
        file = next(
            f
            for f in git.files
            if (f.old_path, f.new_path) == (record["old"], record["new"])
        )
    else:
        consumer = record.get("check", {}).get("consumer") or record.get(
            "entity", {}
        ).get("path")
        if (
            side != "new"
            or not consumer
            or consumer != path
            or any(path in (f.old_path, f.new_path) for f in git.files)
        ):
            return False
        if "edges" in record and not any(
            c["path"] == path and c["start_line"] <= start <= end <= c["end_line"]
            for c in record["citations"]
        ):
            return False
        file = _consumer(selection, path)
    return excerpt(git.repository.root, file, side, start, end)["quote"] == ref["quote"]


def validate_claims(report, root, path, selection=None):
    """Use only the host's matching frozen selection and native observations."""
    claims = load_claims(root, path, report["scope"]["id"])
    return apply_claims(report, claims, selection)


def apply_claims(report, claims, selection):
    records = {e["id"]: e["native"] for e in report["evidence"]}
    gates = {
        o["ref"]
        for o in report["observations"]
        if o["kind"] == "gate" and o["result"] != "unavailable"
    }

    def valid(ref):
        if not isinstance(ref, dict) or not isinstance(ref.get("id"), str):
            return False
        key = ref["id"]
        if key in gates:
            return set(ref) == {"id"} and report["execution"] == "retained"
        try:
            return key in records and _source(records[key], ref, selection)
        except (ValueError, OSError, GitChangeError, StopIteration):
            return False

    accepted, rejected = [], []
    for claim in claims:
        if claim.keys() - {"criterion"} != FIELDS | {"refs"} or (
            "criterion" in claim and not isinstance(claim["criterion"], str)
        ):
            reason = "unsupported claim fields"
        elif not all(valid(ref) for ref in claim["refs"]):
            reason = "unverified citation"
        else:
            accepted.append(dict(claim, kind="lead"))
            continue
        rejected.append(dict(id=claim["id"], reason=reason))
    result = report | dict(findings=group_leads(report, accepted), rejected=rejected)
    if rejected:
        result.update(
            status="incomplete",
            coverage=report["coverage"] | {"required": "incomplete"},
        )
    return result
