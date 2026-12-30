"""Reconstruct local agent runtime from the journal, including older UTC events."""

from datetime import UTC, datetime, timedelta


def _utc(value):
    stamp = datetime.fromisoformat(value)
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=UTC)


def pause_intervals(events, now):
    intervals = []
    start = None
    for event in events:
        kind = event["type"]
        if kind in ("suspended", "paused") and start is None:
            start = _utc(event["timestamp"])
        elif kind in ("continued", "resumed") and start is not None:
            intervals.append((start, _utc(event["timestamp"])))
            start = None
    if start is not None:
        intervals.append((start, now))
    return intervals


def agent_seconds(turn, pauses, now):
    if not turn["started"] or not (turn["ended"] or turn.get("process_identity")):
        return 0.0
    start = _utc(turn["started"])
    end = _utc(turn["ended"]) if turn["ended"] else now
    return elapsed_seconds(start, end, pauses)


def elapsed_seconds(start, end, pauses):
    elapsed = end - start
    for paused, resumed in pauses:
        elapsed -= max(timedelta(), min(end, resumed) - max(start, paused))
    return max(0.0, elapsed.total_seconds())
