from .test_claims import apply, lead, retained


def test_t9(tmp_path):
    report = retained(("test", "PASS", 0))
    report["evidence"][0]["native"]["failure_fingerprint"] = "same"
    a = lead("a", dict(id=report["observations"][0]["ref"]))
    b = dict(a, id="b", consequence="different", next="challenge premise")
    c = dict(a, id="c", behavior="property present")
    d = dict(a, id="d", criterion="other")
    claims = [a, b, c, d]
    result = apply(tmp_path, report, claims)
    assert result == apply(tmp_path, report, claims[::-1])
    merged, conflict, other = result["findings"]
    assert conflict["id"] == "c" and other["id"] == "d"
    assert merged["refs"] == a["refs"]
    assert [p["id"] for p in merged["proposals"]] == ["a", "b"]
    assert merged["kind"] == "lead" and merged["next"]
    report["scope"].update(id="changed", candidate_digest="new")
    changed = apply(tmp_path, report, claims)["findings"][0]
    assert changed["id"] != merged["id"]
    assert changed["candidate"] == "new"
    assert changed["failure_fingerprints"] == merged["failure_fingerprints"] == ["same"]


def test_support(tmp_path):
    report = retained(("a", "FAIL", 1), ("b", "PASS", 0))
    first, second = [dict(id=o["ref"]) for o in report["observations"]]
    a = lead("a", first)
    b = dict(a, id="b", refs=[first, second])
    merged, = apply(tmp_path, report, [b, a])["findings"]
    assert merged["refs"] == sorted([first, second], key=lambda r: r["id"])
