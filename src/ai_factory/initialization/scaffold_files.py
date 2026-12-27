"""Bounded local scaffold reads with descriptor-checked ancestors."""

from pathlib import Path

from ..utils.scope import Boundaries, relative
from ..utils.serialization import parse_json


class ScaffoldFiles:
    def __init__(self, root: str | Path):
        self.root = root

    def read(self, name: str) -> bytes:
        parts = relative(name)
        if not parts:
            raise ValueError("Expected a file path")
        with Boundaries() as stack:
            root = stack.open_workspace(self.root)
            parent = stack.descend(root, parts[:-1])
            return parent.read(parts[-1], 256 * 1024)[0]

    def list(self, name: str) -> list[str]:
        with Boundaries() as stack:
            root = stack.open_workspace(self.root)
            for part in relative(name):
                if root.entry(part) is None:
                    return []
                root = stack.directory(root, part)
            return root.list_names(128)

    def text(self, name: str) -> str:
        return self.read(name).decode("utf-8-sig")

    def json(self, name: str):
        return parse_json(self.text(name))
