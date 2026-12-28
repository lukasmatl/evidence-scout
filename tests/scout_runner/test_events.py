import asyncio
from contextlib import AsyncExitStack

from scout_runner.runtime.events import (
    Candidate,
    Hook,
    Listener,
    before,
    check,
    decided,
    observe,
    prepare,
)


def fail(value):
    raise RuntimeError


def test_extensions():
    async def run():
        inputs, turns, candidates, display, decisions = (Hook() for _ in range(5))
        log = []
        async with AsyncExitStack() as root:
            inputs.listen(root, Listener("first", lambda _: "é"))
            inputs.listen(root, Listener("extra", lambda _: "x", False))
            inputs.listen(root, Listener("missing", fail))
            result = prepare(inputs, "story", 2)
            assert result.contributions[0].byte_count == 2
            assert result.checks.advisory[0].source == "extra"
            assert result.checks.denials[0].source == "missing"
            turns.listen(root, Listener("scope", lambda _: "outside"))
            turns.listen(root, Listener("budget", lambda _: None))
            assert before(turns, "turn").denials[0].reason == "outside"
            candidates.listen(root, Listener("required", fail))
            candidates.listen(root, Listener("review", lambda c: c.digest, False))
            report = check(candidates, Candidate("abc"))
            assert report.denials[0].source == "required"
            assert report.advisory[0].reason == "abc"
            decisions.listen(root, Listener("broken", fail))
            decisions.listen(root, Listener("view", log.append))
            assert decided(decisions, "accepted", log.append)[0].source == "broken"
            assert log == ["accepted", "accepted"]
            async with AsyncExitStack() as child:
                display.listen(child, Listener("view", log.append))
                observe(display, "terminal")
            observe(display, "later")
            assert log[2:] == ["terminal"]

    asyncio.run(run())
