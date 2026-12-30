"""DeepSeek Harness headless JSON protocol."""

import json
from dataclasses import dataclass, replace

from scout_runner.execution.supervisor import InvalidRecord, Observation
from scout_runner.tokens import reported_usage

FLAGS = ("--profile", "--json")
INPUT = "stdin"
PERMISSIONS = "configured"
RESUME = False


def command(executable: str = "dsh") -> tuple[str, ...]:
    return executable, "--profile", "headless", "--json"


@dataclass(frozen=True)
class Turn:
    session: str | None = None
    unknown: int = 0
    terminal: Observation | None = None
    usage: dict | None = None


def decode(turn: Turn, line: str) -> tuple[Turn, Observation | None]:
    event = json.loads(line)
    if turn.terminal is not None or not isinstance(event, dict):
        raise InvalidRecord
    kind = event.get("type")
    if not isinstance(kind, str) or not kind:
        raise InvalidRecord
    if kind == "thinking":
        return turn, None
    session = event.get("sessionId")
    if kind == "session":
        if turn.session is not None or not isinstance(session, str) or not session:
            raise InvalidRecord
        return replace(turn, session=session), Observation.STARTED
    if "sessionId" in event and session != turn.session:
        raise InvalidRecord
    if kind == "error":
        return replace(turn, terminal=Observation.FAILED), Observation.FAILED
    if kind == "final":
        reason = event.get("reason")
        if not turn.session or session != turn.session or not isinstance(reason, dict):
            raise InvalidRecord
        outcome = (
            Observation.COMPLETED
            if reason.get("kind") == "completed"
            else Observation.FAILED
        )
        usage = reported_usage(event.get("usage"))
        return replace(turn, terminal=outcome, usage=usage or None), outcome
    if kind in ("tool", "text"):
        return turn, Observation.PROGRESS
    return replace(turn, unknown=turn.unknown + 1), None


def classify(turn: Turn, returncode: int) -> Observation:
    if returncode == 0 and turn.terminal is Observation.COMPLETED:
        return Observation.COMPLETED
    return Observation.FAILED
