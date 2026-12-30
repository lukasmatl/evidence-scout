"""Codex JSONL protocol. Fold one record at a time per launch."""

import json
from dataclasses import dataclass, replace

from scout_runner.execution.supervisor import InvalidRecord, Observation
from scout_runner.tokens import reported_usage

FLAGS = ("--json", "--sandbox")
INPUT = "stdin"
SANDBOX = "workspace-write"
RESUME = False
COST_USD = None


def command(executable: str = "codex") -> tuple[str, ...]:
    return executable, "exec", "--json", "--sandbox", SANDBOX, "-"


@dataclass(frozen=True)
class Turn:
    session: str | None = None
    items: int = 0
    unknown: int = 0
    terminal: Observation | None = None
    usage: dict[str, int] | None = None


def decode(turn: Turn, line: str) -> tuple[Turn, Observation | None]:
    event = json.loads(line)
    if not isinstance(event, dict) or not isinstance(event.get("type"), str):
        raise InvalidRecord
    kind = event["type"]
    if (
        turn.terminal is not None
        or event.get("thread_id", turn.session) != turn.session
        and kind != "thread.started"
    ):
        raise InvalidRecord
    if kind == "thread.started":
        session = event.get("thread_id")
        if not isinstance(session, str) or not session or turn.session:
            raise InvalidRecord
        return replace(turn, session=session), Observation.STARTED
    if kind == "item.completed":
        if not isinstance(event.get("item"), dict):
            raise InvalidRecord
        return replace(turn, items=turn.items + 1), Observation.PROGRESS
    if kind in (
        "token_count",
        "thread.token_usage.updated",
        "thread/tokenUsage/updated",
    ):
        data = event.get("params", event)
        if isinstance(data, dict):
            data = data.get("tokenUsage", data.get("info", data))
        if isinstance(data, dict):
            data = data.get(
                "total", data.get("total_token_usage", data.get("usage", data))
            )
        usage = reported_usage(data)
        return replace(turn, usage=usage or turn.usage), None
    if kind in ("turn.completed", "turn.failed", "error"):
        usage = event.get("usage")
        if usage is not None and (
            not isinstance(usage, dict)
            or any(type(value) is not int or value < 0 for value in usage.values())
        ):
            raise InvalidRecord
        outcome = (
            Observation.COMPLETED if kind == "turn.completed" else Observation.FAILED
        )
        return replace(turn, terminal=outcome, usage=usage or turn.usage), outcome
    return replace(turn, unknown=turn.unknown + 1), None


def classify(turn: Turn, returncode: int) -> Observation:
    if returncode == 0 and turn.terminal is Observation.COMPLETED:
        return Observation.COMPLETED
    return Observation.FAILED
