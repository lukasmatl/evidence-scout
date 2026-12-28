"""Run-local hooks. Callers supply redacted display events and immutable inputs."""

from collections.abc import Callable
from contextlib import AsyncExitStack
from dataclasses import dataclass
from typing import Generic, TypeVar

T = TypeVar("T")
R = TypeVar("R")
S = TypeVar("S")
U = TypeVar("U")
D = TypeVar("D")


@dataclass(frozen=True)
class Listener(Generic[T, R]):
    source: str
    call: Callable[[T], R]
    required: bool = True


class Hook(Generic[T, R]):
    def __init__(self) -> None:
        self._listeners: dict[object, Listener[T, R]] = {}

    def listen(self, scope: AsyncExitStack, listener: Listener[T, R]) -> None:
        token = object()
        scope.callback(self._listeners.pop, token)
        self._listeners[token] = listener

    def snapshot(self) -> tuple[Listener[T, R], ...]:
        return tuple(self._listeners.values())


@dataclass(frozen=True)
class Finding:
    source: str
    reason: str


@dataclass(frozen=True)
class Checks:
    denials: tuple[Finding, ...]
    advisory: tuple[Finding, ...] = ()


@dataclass(frozen=True)
class Contribution:
    source: str
    content: bytes

    @property
    def byte_count(self) -> int:
        return len(self.content)


@dataclass(frozen=True)
class Preparation:
    contributions: tuple[Contribution, ...]
    checks: Checks


@dataclass(frozen=True)
class Candidate:
    digest: str


def prepare(hook: Hook[S, str], story: S, budget: int) -> Preparation:
    if budget < 0:
        raise ValueError("negative byte budget")
    parts, blocked, omitted = [], [], []
    for listener in hook.snapshot():
        try:
            content = listener.call(story).encode("utf-8")
            if len(content) > budget:
                raise ValueError("byte budget exceeded")
        except Exception as error:
            issues = blocked if listener.required else omitted
            issues.append(Finding(listener.source, str(error) or "input failed"))
            continue
        parts.append(Contribution(listener.source, content))
        budget -= len(content)
    return Preparation(tuple(parts), Checks(tuple(blocked), tuple(omitted)))


def _check(hook: Hook[T, str | None], value: T, mandatory: bool) -> Checks:
    blocked, leads = [], []
    for listener in hook.snapshot():
        try:
            reason = listener.call(value)
        except Exception as error:
            reason = type(error).__name__
        if reason is not None:
            issues = blocked if mandatory or listener.required else leads
            issues.append(Finding(listener.source, reason))
    return Checks(tuple(blocked), tuple(leads))


def before(hook: Hook[U, str | None], turn: U) -> Checks:
    return _check(hook, turn, mandatory=True)


def check(hook: Hook[Candidate, str | None], candidate: Candidate) -> Checks:
    return _check(hook, candidate, mandatory=False)


def observe(hook: Hook[T, None], event: T) -> tuple[Finding, ...]:
    diagnostics = []
    for listener in hook.snapshot():
        try:
            listener.call(event)
        except Exception as error:
            diagnostics.append(Finding(listener.source, type(error).__name__))
    return tuple(diagnostics)


def decided(
    hook: Hook[D, None], decision: D, commit: Callable[[D], None]
) -> tuple[Finding, ...]:
    commit(decision)
    return observe(hook, decision)
