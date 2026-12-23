"""Shared read-only skill helper input contracts."""

import hashlib
from pathlib import Path

from ..utils.scope import Boundaries


def require_input(condition, message):
    if not condition:
        raise ValueError(message)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_bytes(path: str | Path) -> bytes:
    path = Path(path).absolute()
    with Boundaries() as boundaries:
        parent = boundaries.open_workspace(path.parent.resolve())
        return parent.read(path.name, 256 * 1024, single_link=True)[0]


def keyed(items, key):
    result = {key(item): item for item in items}
    require_input(len(result) == len(items), "Duplicate identifier")
    return result
