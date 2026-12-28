import asyncio

import pytest

from scout_runner.runtime.compose import Key, Plugin, compose


def test_scopes():
    events = []
    a, b, c = (Key(name, str) for name in "abc")

    def plugin(key, *needs):
        async def mount(scope, dependencies):
            events.append(key.name)
            scope.callback(events.append, "-" + key.name)
            return {key: key.name + "".join(dependencies.get(k) for k in needs)}

        return Plugin(key.name, needs, (key,), mount)

    async def fail(scope, dependencies):
        scope.callback(events.append, "-fail")
        raise RuntimeError

    async def run():
        for selection, message in [
            ([plugin(b, a)], "missing"),
            ([plugin(a), Plugin("other", (), (a,), fail)], "duplicate"),
            ([plugin(a, b), plugin(b, a)], "cycle"),
        ]:
            with pytest.raises(ValueError, match=message):
                async with compose(selection):
                    pytest.fail()
        assert events == []
        with pytest.raises(RuntimeError):
            async with compose([plugin(b, a), plugin(a), plugin(c)]) as services:
                assert services.get(b) == "ba"
                async with services.child([Plugin("fail", (), (), fail)]):
                    pytest.fail()
        assert events == ["a", "c", "b", "-fail", "-b", "-c", "-a"]

    asyncio.run(run())
