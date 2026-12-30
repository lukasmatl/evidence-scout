"""Bounded provider transport. Protocol decoders own terminal classification."""

import asyncio
import os
import signal
from collections.abc import Callable, Mapping, Sequence
from enum import Enum
from pathlib import Path

RECORD_LIMIT = 2 * 1024 * 1024


class Observation(Enum):
    STARTED = "started"
    PROGRESS = "progress"
    COMPLETED = "completed"
    FAILED = "failed"


class InvalidRecord(ValueError):
    pass


async def _records(stream, decode, emit):
    while True:
        try:
            line = await stream.readline()
        except ValueError:
            raise InvalidRecord("record too large") from None
        if not line:
            return
        try:
            event = decode(line.decode("utf-8").removesuffix("\n"))
            if event is not None and type(event) is not Observation:
                raise ValueError
        except Exception:
            raise InvalidRecord("invalid provider record") from None
        if event is not None:
            emit(event)


async def _discard(stream):
    while await stream.read(65536):
        pass


async def _feed(stream, prompt):
    try:
        stream.write(prompt)
        await stream.drain()
    except (BrokenPipeError, ConnectionResetError):
        pass
    finally:
        stream.close()


async def _stop_group(child, tasks):
    # Stop protocol callbacks before switching stdout to raw draining.
    reader = tasks[1]
    reader.cancel()
    await asyncio.gather(reader, return_exceptions=True)
    tasks.append(asyncio.create_task(_discard(child.stdout)))

    # Only the fresh session created by this invocation owns this group.
    group = child.pid
    if group <= 1 or group == os.getpgrp():
        raise RuntimeError("ambiguous process group")
    try:
        leader_group = os.getpgid(group)
    except ProcessLookupError:
        # The leader can exit while descendants still hold the group.
        leader_group = None
    if leader_group is not None and (
        child.returncode is not None or leader_group != group
    ):
        raise RuntimeError("unexpected process group")
    try:
        os.killpg(group, signal.SIGTERM)
        deadline = asyncio.get_running_loop().time() + 5
        while asyncio.get_running_loop().time() < deadline:
            await asyncio.sleep(0.05)
            os.killpg(group, 0)
        os.killpg(group, signal.SIGKILL)
        while True:
            await asyncio.sleep(0.05)
            os.killpg(group, 0)
    except ProcessLookupError:
        pass
    await asyncio.gather(*tasks, return_exceptions=True)


def _reserved_snapshot(root: Path, journal: Path | None = None):
    """Observe generated files independently of source checkpoint exclusions."""
    snapshot = {}
    for directory, children, files in os.walk(root, onerror=_raise_walk_error):
        children[:] = [name for name in children if name != ".git"]
        if ".evidence-scout" in Path(directory).relative_to(root).parts:
            for name in children + files:
                path = Path(directory) / name
                stat = path.lstat()
                if journal and path in (journal, journal.parent):
                    # Dispatch and telemetry update the live database and create
                    # transient rollback files. Still detect replacement/chmod.
                    snapshot[path] = (stat.st_dev, stat.st_ino, stat.st_mode)
                elif not journal or path != journal.with_name(
                    journal.name + "-journal"
                ):
                    snapshot[path] = stat.st_ctime_ns
        elif ".evidence-scout" in children:
            path = Path(directory) / ".evidence-scout"
            snapshot[path] = path.lstat().st_ctime_ns
    return snapshot


def _raise_walk_error(error):
    raise error


async def supervise(
    argv: Sequence[str],
    *,
    cwd: Path,
    member_roots: Sequence[Path] = (),
    journal: Path | None = None,
    env: Mapping[str, str],
    prompt: bytes,
    timeout: float,
    decode: Callable[[str], Observation | None],
    emit: Callable[[Observation], None],
    dispatched: Callable[[int], None] | None = None,
    pause=None,
) -> int:
    if len(prompt) > 128 * 1024 or not env:
        raise ValueError("invalid prompt size or empty provider environment")
    roots = (cwd, *(path for path in member_roots if not path.is_relative_to(cwd)))
    baseline = [_reserved_snapshot(path, journal) for path in roots]
    deadline = asyncio.get_running_loop().time() + timeout
    if pause:
        async with asyncio.timeout_at(deadline):
            while (status := pause.poll()) == "suspended":
                await asyncio.sleep(0.1)
            if status == "cancelled":
                raise asyncio.CancelledError
    pipe = asyncio.subprocess.PIPE
    child = await asyncio.create_subprocess_exec(
        *argv,
        cwd=cwd,
        env=dict(env),
        start_new_session=True,
        stdin=pipe,
        stdout=pipe,
        stderr=pipe,
        limit=RECORD_LIMIT,
    )
    assert child.stdin and child.stdout and child.stderr
    if dispatched:
        try:
            dispatched(child.pid)
        except BaseException:
            await _stop_group(child, [asyncio.create_task(child.wait())])
            raise
    tasks = [
        asyncio.create_task(_feed(child.stdin, prompt)),
        asyncio.create_task(_records(child.stdout, decode, emit)),
        asyncio.create_task(_discard(child.stderr)),
        asyncio.create_task(child.wait()),
    ]
    running = asyncio.gather(*tasks)
    try:
        async with asyncio.timeout_at(deadline):
            if pause:
                while not running.done():
                    if pause.poll(child) == "cancelled":
                        raise asyncio.CancelledError
                    await asyncio.wait([running], timeout=0.1)
            await asyncio.shield(running)
        return tasks[-1].result()
    finally:
        if pause:
            pause.release()
        cleanup = asyncio.create_task(_stop_group(child, tasks))
        cancelled = False
        while not cleanup.done():
            try:
                await asyncio.shield(cleanup)
            except asyncio.CancelledError:
                cancelled = True
        cleanup.result()
        await asyncio.gather(running, return_exceptions=True)
        if baseline != [_reserved_snapshot(path, journal) for path in roots]:
            raise ValueError("reserved state changed")
        if cancelled:
            raise asyncio.CancelledError
