"""Local founder reporting."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from ai_factory.skills import skill_input


def instant(value):
    t = datetime.fromisoformat(value)
    if not t.tzinfo:
        raise ValueError
    return t.astimezone(UTC)


def ratio(n, d):
    return f"{n / d:.2f}" if d else "unavailable"


def amount(x):
    if type(x) is not int or x < 0:
        raise ValueError
    return x


def report(data, start, end, days):
    if start >= end or type(days) is not int or days < 1:
        raise ValueError
    events = {}
    owners = {}
    for row in data["events"]:
        for key in (
            "event_id account_id opportunity_id "
            "timestamp source campaign event_type currency evidence_ref funnel".split()
        ):
            if not isinstance(row[key], str) or not row[key].strip():
                raise ValueError
        if (
            row["funnel"] not in ("engineering", "local")
            or row["event_type"]
            not in "lead qualified_call demo proposal signed invoiced "
            "collected cancellation refund visit_requested "
            "visit_booked visit_held".split()
        ):
            raise ValueError
        c = row["currency"]
        if len(c) != 3 or not c.isascii() or not c.isalpha() or not c.isupper():
            raise ValueError
        amount(row["amount"])
        instant(row["timestamp"])
        if row["event_type"] == "demo" and "minutes" in row:
            amount(row["minutes"])
        if (
            owners.setdefault(row["opportunity_id"], row["account_id"])
            != row["account_id"]
            or events.setdefault(row["event_id"], row) != row
        ):
            raise ValueError
    lines = [f"# Daily [{start}, {end}) · maturity {days} days"]
    groups = {(r["funnel"], r["currency"]) for r in events.values()} | {
        (x["funnel"], x["currency"]) for x in data.get("costs", [])
    }
    for funnel, c in sorted(groups or {("engineering", "unavailable")}):
        first = {}
        paid = set()
        new = set()
        period = []
        for r in sorted(events.values(), key=lambda r: instant(r["timestamp"])):
            t = instant(r["timestamp"])
            if (r["funnel"], r["currency"]) != (funnel, c) or t >= end:
                continue
            kind = r["event_type"]
            if kind == "collected" and r["amount"] and r["account_id"] not in paid:
                paid.add(r["account_id"])
                if t >= start:
                    new.add(r["account_id"])
            key = (r["opportunity_id"], kind)
            if kind in ("refund", "cancellation") or key not in first:
                first[key] = t
                if t >= start:
                    period.append(r)

        def rows(k, period=period):
            return [r for r in period if r["event_type"] == k]

        def total(k):
            return sum(r["amount"] for r in rows(k))

        cohort = [
            r
            for r in rows("proposal")
            if instant(r["timestamp"]) + timedelta(days=days) <= end
        ]
        wins = sum(
            first.get((r["opportunity_id"], "collected"), end)
            < instant(r["timestamp"]) + timedelta(days=days)
            for r in cohort
        )
        calls = len(rows("qualified_call"))
        demos = rows("demo")
        effort = (
            ratio(
                sum(r.get("minutes", 0) for r in demos),
                len({r["account_id"] for r in demos}),
            )
            if all("minutes" in r for r in demos)
            else "unavailable"
        )
        net = total("collected") - total("refund")
        costs = next(
            (
                x
                for x in data.get("costs", [])
                if (x["funnel"], x["currency"]) == (funnel, c)
            ),
            {},
        )
        keys = ["media", "tools", "presales_labor"]
        cac = (
            ratio(Decimal(sum(amount(costs[k]) for k in keys)) / 100, len(new))
            if all(k in costs for k in keys)
            else "unavailable"
        )
        hourly = ratio(Decimal(net) * 60 / 100, amount(costs.get("founder_minutes", 0)))
        blocker, experiment = (
            ("Access", "Test a warm introduction")
            if not calls
            else ("Demo effort", "Limit preparation to 15 minutes")
            if effort != "unavailable" and Decimal(effort) > 15
            else ("Decision delay", "Ask for a decision date")
        )
        lines.extend(
            [
                f"## {funnel} {c}",
                f"Qualified calls {calls} · demo minutes/account {effort}"
                f" · mature conversion {ratio(wins, len(cohort))}",
                f"Signed {total('signed') / 100:.2f}"
                f" · invoiced {total('invoiced') / 100:.2f}"
                f" · collected {total('collected') / 100:.2f}"
                f" · refunds {total('refund') / 100:.2f}"
                f" · cancellations {len(rows('cancellation'))} · net {net / 100:.2f}",
                f"New accounts {len(new)} · acquisition cost {cac}"
                f" · effective revenue/hour {hourly}",
                f"Blocker hypothesis {blocker}. Next experiment — {experiment}.",
            ]
        )
        lines.extend(
            f"- {r['source']} / {r['campaign']} · {r['event_type']}"
            f" · {r['amount'] / 100:.2f}"
            for r in period
        )
    return "\n".join(lines)


def daily(path, start, end, days):
    try:
        return report(
            json.loads(skill_input.read_bytes(path)), instant(start), instant(end), days
        )
    except (ValueError, TypeError, KeyError, OSError, OverflowError):
        return "Blocked: check ledger and period."
