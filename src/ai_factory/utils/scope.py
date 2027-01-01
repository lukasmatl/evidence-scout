"""Descriptor-bound workspace inspection and create-only filesystem operations."""

import hashlib
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path

from .diagnostics import diagnostic


class ScopeError(ValueError):
    def __init__(self, code: str, message: str, exit_code: int = 2):
        super().__init__(message)
        self.diagnostic = diagnostic(code, message, exit_code)


def digest(content: str | bytes) -> str:
    return hashlib.sha256(
        content.encode() if isinstance(content, str) else content
    ).hexdigest()


def path_binding(path: str | Path) -> str:
    return digest(os.path.abspath(path))


def relative(path: str) -> tuple[str, ...]:
    if path == ".":
        return ()
    parts = tuple(path.split("/"))
    if (
        "\\" in path
        or "\0" in path
        or len(parts) > 32
        or any(part in ("", ".", "..") for part in parts)
    ):
        raise ScopeError("unsafe-scope", "Use exact workspace-relative paths.")
    return parts


def _name(name: str) -> str:
    if len(relative(name)) != 1:
        raise ScopeError("unsafe-scope", "Expected a single path component.")
    return name


def identity(info: os.stat_result) -> tuple[int, int]:
    return info.st_dev, info.st_ino


def _same(actual: os.stat_result, expected: os.stat_result) -> bool:
    return identity(actual) == identity(expected) and (
        stat.S_IFMT(actual.st_mode) == stat.S_IFMT(expected.st_mode)
    )


def _changed() -> ScopeError:
    return ScopeError("boundary-changed", "A filesystem boundary changed.", 3)


@dataclass(frozen=True)
class Directory:
    path: Path
    fd: int
    stat: os.stat_result
    parent: "Directory | None" = None

    def check(self) -> None:
        if self.parent is not None:
            self.parent.check()
        try:
            named = self.path.lstat()
            held = os.fstat(self.fd)
        except OSError as exc:
            raise _changed() from exc
        if (
            not _same(named, self.stat)
            or not _same(held, self.stat)
            or self.path.resolve() != self.path
        ):
            raise _changed()

    def entry(self, name: str) -> os.stat_result | None:
        self.check()
        try:
            result = os.stat(_name(name), dir_fd=self.fd, follow_symlinks=False)
        except FileNotFoundError:
            result = None
        self.check()
        return result

    def list_names(self, limit: int = 512) -> list[str]:
        self.check()
        with os.scandir(self.fd) as entries:
            names = []
            for entry in entries:
                if len(names) >= limit:
                    raise ScopeError("inspection-limit", "Directory limit exceeded.", 3)
                names.append(entry.name)
        self.check()
        return sorted(names, key=lambda name: name.encode("utf-16-be", "surrogatepass"))

    def read(self, name: str, limit: int, *, single_link: bool = False):
        info = self.entry(name)
        if info is None:
            raise FileNotFoundError(self.path / name)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_size > limit
            or (single_link and info.st_nlink != 1)
        ):
            raise ScopeError("unsafe-file", "Expected a bounded regular file.")
        try:
            fd = os.open(
                name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=self.fd
            )
        except OSError as exc:
            raise _changed() from exc
        with os.fdopen(fd, "rb") as stream:
            actual = os.fstat(stream.fileno())
            if not _same(actual, info):
                raise _changed()
            data = stream.read(limit + 1)
            after = os.fstat(stream.fileno())
        named = self.entry(name)
        if (
            named is None
            or not _same(named, info)
            or any(
                getattr(current, field) != getattr(info, field)
                for current in (actual, after, named)
                for field in (
                    "st_mtime_ns",
                    "st_ctime_ns",
                    "st_size",
                    "st_mode",
                    "st_nlink",
                )
            )
            or len(data) != info.st_size
        ):
            raise _changed()
        return data, info

    def mkdir(self, name: str, mode: int = 0o755) -> None:
        self.check()
        os.mkdir(_name(name), mode, dir_fd=self.fd)
        self.check()

    def write_new(
        self, name: str, data: bytes, mode: int = 0o644, *, fixed_mode: bool = False
    ) -> None:
        self.check()
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        fd = os.open(_name(name), flags, mode, dir_fd=self.fd)
        with os.fdopen(fd, "wb") as stream:
            if fixed_mode:
                os.fchmod(stream.fileno(), mode)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        self.check()


class Boundaries:
    def __init__(self):
        self._fds: list[int] = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        while self._fds:
            os.close(self._fds.pop())

    def directory(self, parent: Directory | None = None, name: str = "") -> Directory:
        path = parent.path / _name(name) if parent else Path("/")
        info = parent.entry(name) if parent else path.lstat()
        if info is None:
            raise ScopeError("missing-root", "A selected directory is absent.")
        if not stat.S_ISDIR(info.st_mode):
            raise ScopeError(
                "unsafe-root", "A path component is not a regular directory."
            )
        try:
            fd = os.open(
                name if parent else path,
                os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                dir_fd=parent.fd if parent else None,
            )
        except OSError as exc:
            raise _changed() from exc
        self._fds.append(fd)
        actual = os.fstat(fd)
        if not _same(actual, info):
            raise _changed()
        result = Directory(path, fd, actual, parent)
        result.check()
        return result

    def open_workspace(
        self, path: str | Path, *, depth_limit: bool = False
    ) -> Directory:
        parts = Path(os.path.abspath(path)).parts[1:]
        if depth_limit and len(parts) > 32:
            raise ScopeError("scope-limit", "Workspace depth limit exceeded.", 3)
        return self.descend(self.directory(), parts)

    def descend(self, root: Directory, parts: tuple[str, ...]) -> Directory:
        for name in parts:
            root = self.directory(root, name)
        return root

    def file_image(self, root: Directory, path: str) -> dict | None:
        parts = relative(path)
        if not parts:
            raise ScopeError("unsafe-scope", "Expected a managed file.")
        for part in parts[:-1]:
            if root.entry(part) is None:
                return None
            root = self.directory(root, part)
        if root.entry(parts[-1]) is None:
            return None
        data, info = root.read(parts[-1], 256 * 1024, single_link=True)
        return {
            "type": "file",
            "mode": stat.S_IMODE(info.st_mode),
            "sha256": digest(data),
        }


DEFAULT_CENTER = ".evidence-scout/factory"


def validate_destination(destination: str, repositories: list[str]) -> None:
    if destination == DEFAULT_CENTER:
        for repository in repositories:
            if under(relative(repository), relative(DEFAULT_CENTER)):
                raise ScopeError(
                    "destination-overlaps-scope", "Repository inside managed storage."
                )
        return
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", destination):
        raise ScopeError("unsafe-destination", "Use a logical sibling directory name.")
    for path in repositories:
        parts = relative(path)
        if not parts or parts[0] == destination:
            raise ScopeError(
                "destination-overlaps-scope",
                "Choose a Command Center directory separate from the "
                "assessed checkouts.",
            )


def under(path: tuple[str, ...], prefix: tuple[str, ...]) -> bool:
    return path[: len(prefix)] == prefix


def pruned(path, exclusions, *, internal=False) -> bool:
    names = {
        ".git",
        "node_modules",
        "bin",
        "obj",
        ".factory-runtime",
        ".code-scout",
        ".evidence-scout",
    }
    if internal and path[:2] == (".evidence-scout", "factory"):
        names.remove(".evidence-scout")
    return any(under(path, prefix) for prefix in exclusions) or any(
        part in names or path[index : index + 2] == ("vendor", "bundle")
        for index, part in enumerate(path)
    )


@dataclass(frozen=True)
class RepositoryRoot:
    root: Directory
    exclusions: list[tuple[str, ...]]
    binding: str


def _marker(root: Directory) -> bool:
    info = root.entry(".git")
    if info is not None and not stat.S_ISDIR(info.st_mode):
        raise ScopeError(
            "unsupported-git-layout", "Expected an in-place Git directory."
        )
    return info is not None


def roots(
    stack: Boundaries,
    workspace: str | Path | None = None,
    repos: list[str] | None = None,
    excludes: tuple[str, ...] = (),
):
    if len(excludes) > 32 or (repos is not None and len(repos) > 32):
        raise ScopeError("scope-limit", "Too many roots or exclusions.")
    exclusions = [relative(path) for path in excludes]
    if repos == []:
        return []
    selected = None if repos is None else [relative(path) for path in repos]
    if selected is not None and (
        len(set(selected)) != len(selected)
        or any(pruned(path, exclusions) for path in selected)
    ):
        raise ScopeError("scope-conflict", "Repository selections overlap or repeat.")
    current = stack.open_workspace(workspace or ".", depth_limit=True)
    if selected is None:
        candidates = []
        ancestor = current
        while ancestor is not None:
            if not pruned((), exclusions) and _marker(ancestor):
                candidates.append(ancestor)
            if workspace is not None:
                break
            ancestor = ancestor.parent
        if len(candidates) == 1:
            root = candidates[0]
            below = current.path.relative_to(root.path).parts
            if not pruned(below, []):
                return [
                    RepositoryRoot(
                        root,
                        [below + path for path in exclusions],
                        path_binding(root.path),
                    )
                ]
        raise ScopeError("scope-needs-input", "Select exact repositories.", 3)
    result = []
    identities = set()
    for path in selected:
        root = stack.descend(current, path)
        key = identity(root.stat)
        if key in identities:
            raise ScopeError(
                "scope-conflict", "Repository selections repeat a directory."
            )
        if not _marker(root):
            raise ScopeError("not-a-repository", "Selected root lacks a Git directory.")
        identities.add(key)
        result.append(
            RepositoryRoot(
                root,
                [prefix[len(path) :] for prefix in exclusions if under(prefix, path)],
                path_binding(root.path),
            )
        )
    return result
