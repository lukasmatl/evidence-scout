"""Compose trusted built-ins for a run or provider turn."""

from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Mapping
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter
from types import MappingProxyType
from typing import Generic, TypeVar, cast

T = TypeVar("T")


@dataclass(frozen=True)
class Key(Generic[T]):
    name: str
    kind: type[T]


@dataclass(frozen=True)
class Plugin:
    id: str
    requires: tuple[Key, ...]
    provides: tuple[Key, ...]
    mount: Callable[[AsyncExitStack, "Services"], Awaitable[Mapping[Key, object]]]


@dataclass(frozen=True)
class Services:
    bindings: Mapping[Key, object]
    _stack: AsyncExitStack

    def get(self, key: Key[T]) -> T:
        return cast(T, self.bindings[key])

    def child(self, selected: Iterable[Plugin]):
        return compose(selected, self)


def ordered(
    selected: Iterable[Plugin], inherited: Mapping[Key, object]
) -> list[Plugin]:
    plugins: dict[str, Plugin] = {}
    owners: dict[Key, str] = {}
    for plugin in selected:
        if plugin.id in plugins:
            raise ValueError(f"duplicate plugin {plugin.id}")
        plugins[plugin.id] = plugin
        for key in plugin.provides:
            if key in owners or key in inherited:
                raise ValueError(f"duplicate owner for {key.name}")
            owners[key] = plugin.id

    graph = TopologicalSorter()
    for plugin in plugins.values():
        graph.add(plugin.id)
    for plugin in plugins.values():
        for key in plugin.requires:
            if key in inherited:
                continue
            if key not in owners:
                raise ValueError(f"missing service {key.name} for {plugin.id}")
            graph.add(plugin.id, owners[key])
    try:
        graph.prepare()
    except CycleError as error:
        raise ValueError(f"service cycle {error.args[1]}") from error
    result = []
    ordinal = {name: index for index, name in enumerate(plugins)}
    while graph.is_active():
        ready = sorted(graph.get_ready(), key=ordinal.__getitem__)
        result.extend(plugins[name] for name in ready)
        graph.done(*ready)
    return result


@asynccontextmanager
async def compose(
    selected: Iterable[Plugin], parent: Services | None = None
) -> AsyncIterator[Services]:
    bindings = dict(parent.bindings) if parent else {}
    order = ordered(selected, bindings)
    async with AsyncExitStack() as stack:
        if parent:
            parent._stack.push_async_callback(stack.aclose)
        for plugin in order:
            scope = await stack.enter_async_context(AsyncExitStack())
            dependencies = {key: bindings[key] for key in plugin.requires}
            provided = await plugin.mount(
                scope, Services(MappingProxyType(dependencies), scope)
            )
            if not isinstance(provided, Mapping) or provided.keys() != set(
                plugin.provides
            ):
                raise ValueError(f"invalid bindings for {plugin.id}")
            for key in plugin.provides:
                if not isinstance(provided[key], key.kind):
                    raise TypeError(f"invalid service {key.name}")
                bindings[key] = provided[key]
        yield Services(MappingProxyType(bindings), stack)
