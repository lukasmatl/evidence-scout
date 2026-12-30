import json

from ai_factory.skills.daily import daily


def test_daily(tmp_path):
    path = tmp_path / "events.json"

    def run():
        raw = json.dumps(
            dict(
                events=events,
                costs=[
                    dict(
                        funnel="engineering",
                        currency="EUR",
                        media=100,
                        tools=100,
                        presales_labor=100,
                        founder_minutes=60,
                    )
                ],
            )
        ).encode()
        path.write_bytes(raw)
        result = daily(path, "2026-01-01T00:00Z", "2026-02-01T00:00Z", 7)
        assert path.read_bytes() == raw
        return result

    events = [
        dict(
            event_id=str(i),
            account_id="a",
            opportunity_id=o,
            timestamp=t,
            source="s",
            campaign="c",
            event_type=k,
            amount=1000,
            currency="EUR",
            evidence_ref="ref",
            funnel="engineering",
        )
        for i, (o, k, t) in enumerate(
            [
                ("a", "qualified_call", "2026-01-01T00:30+01:00"),
                ("a", "qualified_call", "2026-01-02T00:00Z"),
                ("a", "collected", "2026-01-03T00:00Z"),
                ("b", "collected", "2026-01-04T00:00Z"),
                ("b", "refund", "2026-01-05T00:00Z"),
            ]
        )
    ]
    events.append(events[-1].copy())
    result = run()
    for expected in [
        "Qualified calls 0",
        "conversion unavailable",
        "net 10.00",
        "acquisition cost 3.00",
        "revenue/hour 10.00",
    ]:
        assert expected in result
    events[-1]["amount"] = 1
    assert run().startswith("Blocked")
