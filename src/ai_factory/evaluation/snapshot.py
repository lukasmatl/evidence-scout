"""Private per-invocation skill trees."""

import os
import stat
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..equip.evaluate import Target
from ..utils.scope import Boundaries, Directory, relative
from .models import Identity, Snapshot


@dataclass(frozen=True)
class Staged:
    snapshot: Snapshot
    skill: Path
    output: Path
    cwd: Path


def _collect(directory: Directory, tree, prefix=""):
    for name in os.listdir(directory.fd):
        info = directory.entry(name)
        if info is None:
            raise ValueError("Skill entry disappeared")
        key = prefix + name
        if stat.S_ISDIR(info.st_mode):
            tree[key] = None
            with Boundaries() as child:
                _collect(child.directory(directory, name), tree, key + "/")
        else:
            data, actual = directory.read(name, info.st_size)
            tree[key] = data, actual.st_mode & 0o777
    directory.check()


def _validate(key):
    if not relative(key):
        raise ValueError("Empty snapshot path")


@contextmanager
def stage(target: "Target", workspace: Path):
    temporary_parent = None
    tree = target.files.copy()
    name = target.logical_id
    if target.source is not None:
        with Boundaries() as stack:
            source = stack.open_workspace(target.source)
            evidence = workspace.resolve() / ".evidence-scout/factory/evaluations"
            if evidence.is_relative_to(source.path):
                raise ValueError("Skill contains evaluation evidence destination")
            temporary_parent = Path("/tmp").resolve()
            if temporary_parent.is_relative_to(source.path):
                raise ValueError("Skill contains snapshot destination")
            name = source.path.name
            _collect(source, tree)
    if len(relative(name)) != 1:
        raise ValueError("Invalid skill basename")
    for key in tree:
        _validate(key)

    with TemporaryDirectory(dir=temporary_parent) as temporary:
        root = Path(temporary).resolve()
        skill = root / "input" / name
        output = root / "output"
        cwd = root / "work"
        skill.mkdir(parents=True)
        output.mkdir()
        cwd.mkdir()
        for key, entry in sorted(tree.items()):
            path = skill / key
            if entry is None:
                path.mkdir()
                continue
            data, mode = entry
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(data)
            path.chmod(mode & 0o777)
        identity = Identity(target.origin, target.logical_id, target.scope)
        yield Staged(_snapshot(identity, tree), skill, output, cwd)


def verify(staged: Staged):
    tree = {}
    with Boundaries() as stack:
        _collect(stack.open_workspace(staged.skill), tree)
    return _snapshot(staged.snapshot.identity, tree) == staged.snapshot


def _snapshot(identity, tree):
    digest = sha256()
    count = 0
    for key, entry in sorted(tree.items()):
        if entry is not None:
            data, mode = entry
            encoded = os.fsencode(key)
            digest.update(len(encoded).to_bytes(8))
            digest.update(encoded)
            digest.update(mode.to_bytes(8))
            digest.update(len(data).to_bytes(8))
            digest.update(data)
            count += 1
    return Snapshot(identity, digest.hexdigest(), count)
