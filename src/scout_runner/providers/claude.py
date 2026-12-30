"""Claude Code print-mode stream protocol."""

import json
import math
from dataclasses import dataclass, replace

from scout_runner.execution.supervisor import InvalidRecord, Observation

FLAGS = ("-p", "--output-format", "--verbose")
INPUT = "stdin"
PERMISSIONS = "configured"
RESUME = False
COST_USD = "total_cost_usd"


def command(executable: str = "claude") -> tuple[str, ...]:
    return executable, "-p", "--output-format", "stream-json", "--verbose"


@dataclass(frozen=True)
class Turn:
    session: str | None = None
    unknown: int = 0
    terminal: Observation | None = None
    permission_denied: bool = False
    cost_usd: float | None = None
    usage: dict[str, int] | None = None


def decode(turn: Turn, line: str) -> tuple[Turn, Observation | None]:
    event = json.loads(line)
    if turn.terminal is not None or not isinstance(event, dict):
        raise InvalidRecord
    kind = event.get("type")
    if not isinstance(kind, str) or not kind:
        raise InvalidRecord
    if "session_id" in event:
        session = event["session_id"]
        if (
            not isinstance(session, str)
            or not session
            or turn.session not in (None, session)
        ):
            raise InvalidRecord
        turn = replace(turn, session=session)

    if kind == "system" and event.get("subtype") == "init":
        if not turn.session:
            raise InvalidRecord
        return turn, Observation.STARTED
    if kind == "error":
        return replace(turn, terminal=Observation.FAILED), Observation.FAILED
    if kind in ("assistant", "user"):
        return turn, Observation.PROGRESS
    if kind != "result":
        return replace(turn, unknown=turn.unknown + 1), None

    cost = event.get(COST_USD)
    if cost is not None and (
        type(cost) not in (int, float)
        or cost < 0
        or (isinstance(cost, float) and not math.isfinite(cost))
    ):
        raise InvalidRecord
    denials = event.get("permission_denials", [])
    if not isinstance(denials, list):
        raise InvalidRecord
    denied = bool(denials)
    success = (
        event.get("subtype") == "success"
        and event.get("is_error", False) is False
        and not event.get("error")
        and not denied
    )
    outcome = Observation.COMPLETED if success else Observation.FAILED
    return replace(
        turn,
        terminal=outcome,
        permission_denied=denied,
        cost_usd=cost,
        usage={
            key: value
            for key, value in event["usage"].items()
            if key
            in (
                "input_tokens",
                "output_tokens",
                "total_tokens",
                "cache_read_input_tokens",
                "cache_creation_input_tokens",
            )
            and type(value) is int
            and value >= 0
        }
        if isinstance(event.get("usage"), dict)
        else None,
    ), outcome


def classify(turn: Turn, returncode: int) -> Observation:
    if (
        returncode == 0
        and turn.terminal is Observation.COMPLETED
        and not turn.permission_denied
    ):
        return Observation.COMPLETED
    return Observation.FAILED
