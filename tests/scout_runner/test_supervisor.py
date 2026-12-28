import asyncio
import sys

import pytest

from scout_runner.execution.supervisor import InvalidRecord, Observation, supervise


def test_pipe_pressure(tmp_path):
    events = []
    script = """
import os, sys
assert sys.stdin.buffer.read() == b'prompt'
assert os.getcwd() == os.environ['EXPECTED']
os.write(1,b'sta')
os.write(2,b'secret'*500000)
os.write(1,b'rt\\n')
"""
    assert (
        asyncio.run(
            supervise(
                [sys.executable, "-c", script],
                cwd=tmp_path,
                env={"EXPECTED": str(tmp_path.resolve())},
                prompt=b"prompt",
                timeout=5,
                decode=lambda line: Observation.STARTED if line == "start" else line,
                emit=events.append,
            )
        )
        == 0
    )
    assert events == [Observation.STARTED]


def test_oversize(tmp_path):
    events = []
    with pytest.raises(InvalidRecord, match="^record too large$"):
        asyncio.run(
            supervise(
                [sys.executable, "-c", "print('secret'*500000)"],
                cwd=tmp_path,
                env={"LANG": "C"},
                prompt=b"",
                timeout=5,
                decode=lambda line: line,
                emit=events.append,
            )
        )
    assert not events


@pytest.mark.parametrize("cancel", [True, False])
def test_owned_writer_stops_before_return(tmp_path, cancel):
    import fcntl

    script = """
import fcntl, os, signal
if os.fork():
    signal.pause()
    os._exit(0)
signal.signal(signal.SIGTERM, signal.SIG_IGN)
writer = open('writer', 'w')
fcntl.flock(writer, fcntl.LOCK_EX)
print('ready', flush=True)
os.close(1)
os.close(2)
signal.pause()
"""

    async def run():
        ready = asyncio.Event()
        task = asyncio.create_task(
            supervise(
                [sys.executable, "-c", script],
                cwd=tmp_path,
                env={"LANG": "C"},
                prompt=b"",
                timeout=10 if cancel else 1,
                decode=lambda line: Observation.STARTED,
                emit=lambda event: ready.set(),
            )
        )
        await asyncio.wait_for(ready.wait(), 3)
        if cancel:
            task.cancel()
        with pytest.raises(asyncio.CancelledError if cancel else TimeoutError):
            await task
        with (tmp_path / "writer").open() as writer:
            fcntl.flock(writer, fcntl.LOCK_EX | fcntl.LOCK_NB)

    asyncio.run(run())


@pytest.mark.parametrize("status", [0, 1])
def test_provider_cache_write(tmp_path, status):
    cache = tmp_path / "member/.evidence-scout/code-scout/cache"
    cache.mkdir(parents=True)
    with pytest.raises(ValueError, match="reserved state"):
        asyncio.run(
            supervise(
                [sys.executable,
                 "-c",
                 "import sys; sys.stdin.read(); open(sys.argv[1], 'w').close();"
                 "sys.exit(int(sys.argv[2]))",
                 str(cache / "copy.py"), str(status)],
                cwd=tmp_path,
                env={"EXPECTED": str(tmp_path)},
                prompt=b"prompt",
                timeout=5,
                decode=lambda line: None,
                emit=lambda event: None,
            )
        )
