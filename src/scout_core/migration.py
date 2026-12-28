"""Offline workspace migration. Keep the original trees as the recovery copy."""

import argparse
import fcntl
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
from contextlib import ExitStack, closing
from pathlib import Path

from scout_core.storage import OWNED, ROOT, components

DB = "code-scout.db"


def _inventory(path: Path, locks: ExitStack | None = None) -> dict[Path, bytes]:
    if path.is_symlink():
        raise ValueError(f"Unsafe link {path}")
    if path.is_dir():
        result = {path: b""}
        for child in path.iterdir():
            result.update(_inventory(child, locks))
        return result
    if not path.is_file() or path.name == DB + "-journal":
        raise ValueError(f"Unsupported entry {path}")
    with path.open("rb") as stream:
        if locks is not None and (path.name.endswith(".lock") or "locks" in path.parts):
            handle = locks.enter_context(path.open("rb"))
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return {path: hashlib.file_digest(stream, "sha256").digest()}


def _snapshot(path: Path) -> None:
    # Open only the verified private copy. SQLite replays committed WAL frames
    # and rebuilds its transient shared memory without touching original evidence.
    path.with_name(DB + "-shm").unlink(missing_ok=True)
    with closing(sqlite3.connect(path)) as db:
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError(f"Invalid database {path}")
        if db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]:
            raise ValueError("Busy snapshot")


def _restore(root: Path, pending: Path) -> None:
    if (pending / "plan").is_symlink():
        raise ValueError("Unsafe plan")
    plan = json.loads((pending / "plan").read_text())
    for tool, record in plan.items():
        names = record["names"]
        if tool not in OWNED or not set(names) <= set(OWNED[tool]):
            raise ValueError("Invalid migration plan")
        target = root.joinpath(*components(tool))
        old = root / ("." + tool)
        backup = pending / tool
        if any(p.is_symlink() for p in (target, old, backup, pending / "stage")):
            raise ValueError("Unsafe recovery path")
        if not (pending / "stage" / tool).exists():
            if target.stat().st_ino != record["inode"]:
                raise ValueError("Changed destination")
            target.rename(pending / "stage" / tool)
        for name in names:
            if (backup / name).exists():
                if os.path.lexists(old / name):
                    raise FileExistsError(old / name)
                (backup / name).rename(old / name)
    pending.rename(pending.with_name("aborted-" + str(pending.stat().st_ino)))


def _check_writer(old: Path, locks: ExitStack) -> None:
    # SQLite RESERVED_BYTE and WAL_WRITE_LOCK. Repeat after reading files
    # because closing any descriptor for the inode releases POSIX locks.
    for name, offset in ((DB, 0x40000001), (DB + "-shm", 120)):
        path = old / name
        if path.is_file() and not path.is_symlink():
            handle = locks.enter_context(path.open("rb"))
            fcntl.lockf(handle, fcntl.LOCK_SH | fcntl.LOCK_NB, 1, offset)


def migrate(workspace: Path, *, apply: bool = False) -> list[str]:
    root = workspace.resolve(strict=True)
    home = Path.home().resolve()
    with ExitStack() as locks:
        user = []
        if home != root:
            config = home / ".code-scout/config.yaml"
            if os.path.lexists(config):
                _private(home / ".code-scout")
                _private(config)
                if not config.is_file():
                    raise ValueError(config)
                _move(home, False, {"code-scout": ("config.yaml",)})
        history = _history(root, home, locks, apply)
        if home != root:
            user = _move(home, apply, {"code-scout": ("config.yaml",)})

        return history + user + _move(root, apply, OWNED)


def _private(path):
    if path.name.endswith(".lock") and path.is_file() and not path.is_symlink():
        info = path.stat()
        if (info.st_uid, info.st_nlink) == (
            os.getuid(),
            1,
        ) and not info.st_mode & 0o022:
            return
    info = path.lstat()
    if path.is_symlink() or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError(path)


def _history(root, home, locks, apply):
    parts = components("scout-runner", private_workspace=root)
    old = home / ".local/state/scout-runner" / parts[2]
    target = home.joinpath(*parts)
    pending = old.with_name(old.name + ".pending")
    backup = old.with_name(old.name + ".backup")
    recovering = os.path.lexists(pending)
    if recovering:
        if os.path.lexists(old) or os.path.lexists(backup):
            raise FileExistsError(pending)
        old = pending
    if not os.path.lexists(old):
        return []
    for location in (old, target):
        for parent in location.relative_to(home).parents:
            if (home / parent).is_symlink():
                raise PermissionError(parent)
        if os.path.lexists(location):
            _private(location)
            for item in location.iterdir():
                _private(item)
        if apply:
            location.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if location.parent.exists():
            for member in (*reversed(root.parents), root):
                info = member.stat()
                fence = location.parent / f"{info.st_dev}-{info.st_ino}.lock"
                if apply or fence.exists():
                    if os.path.lexists(fence):
                        _private(fence)
                    fd = os.open(fence, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
                    handle = locks.enter_context(os.fdopen(fd, "r+"))
                    mode = fcntl.LOCK_EX if member == root else fcntl.LOCK_SH
                    fcntl.flock(handle, mode | fcntl.LOCK_NB)
        writer = location / "writer.lock"
        if writer.exists():
            handle = locks.enter_context(writer.open("rb"))
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    if target.exists() and not recovering:
        raise FileExistsError(target)
    report = [f"{old} -> {target}"]
    with tempfile.TemporaryDirectory(dir=target.parent if apply else None) as temp:
        stage = Path(temp)
        for path in old.glob("*.sqlite"):
            copy = stage / path.name
            copy.touch(mode=0o600)
            with (
                closing(
                    sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
                ) as source,
                closing(sqlite3.connect(copy)) as dest,
            ):
                source.execute("BEGIN")
                source.backup(dest)
                if dest.execute("PRAGMA user_version").fetchone() != (1,):
                    raise ValueError(path)
                if dest.execute("PRAGMA foreign_key_check").fetchone():
                    raise ValueError(path)
                if dest.execute(
                    """SELECT 1 FROM stories s WHERE spent != (
                        SELECT count(*) FROM turns t
                        WHERE t.run_id=s.run_id AND t.story_id=s.story_id
                    ) LIMIT 1"""
                ).fetchone():
                    raise ValueError("Inconsistent runner budget")
                for query in (
                    "SELECT id, generation FROM runs ORDER BY id",
                    "SELECT * FROM events ORDER BY run_id, seq",
                    "SELECT run_id, sum(spent) FROM stories GROUP BY run_id",
                    "SELECT run_id, sum(cost_usd) FROM turns GROUP BY run_id",
                ):
                    rows = source.execute(query).fetchall()
                    if rows != dest.execute(query).fetchall():
                        raise ValueError(path)
                if dest.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                    raise ValueError(path)
                if dest.execute("SELECT id, workspace FROM runs").fetchall() != [
                    (path.stem, str(root))
                ]:
                    raise ValueError(path)
                if source.serialize()[100:] != dest.serialize()[100:]:
                    raise ValueError(path)
        if apply:
            if recovering and target.exists():
                if _inventory(stage) != _inventory(target):
                    raise ValueError(target)
                pending.rename(backup)
                return report
            if backup.exists():
                raise FileExistsError(backup)
            if not recovering:
                old.rename(pending)
            stage.rename(target)
            pending.rename(backup)
    return report


def _move(root, apply, owned):
    shared = root / ROOT
    pending = shared / ".migration-pending"
    if shared.is_symlink() or pending.is_symlink():
        raise ValueError("Unsafe migration root")
    with ExitStack() as locks:
        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
        locks.callback(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if pending.exists():
            if not apply:
                return ["Interrupted migration requires --apply to recover"]
            _restore(root, pending)
        plan: dict[str, list[str]] = {}
        inventory = {}
        for tool, allowed in owned.items():
            old = root / ("." + tool)
            target = root.joinpath(*components(tool))
            if old.is_symlink() or (old.exists() and not old.is_dir()):
                raise ValueError(f"Invalid source {old}")
            names = [name for name in allowed if os.path.lexists(old / name)]
            if not names:
                continue
            if os.path.lexists(target):
                raise FileExistsError(target)
            if tool == "code-scout":
                if (old / (DB + "-journal")).exists() or (
                    DB not in names and any(n.startswith(DB) for n in names)
                ):
                    raise ValueError("Unsettled SQLite sidecars")
            plan[tool] = names
            for name in names:
                inventory.update(_inventory(old / name, locks))
        report = [
            f"{p.relative_to(root)} -> {ROOT}/{tool}/{name}"
            for tool, names in plan.items()
            for name in names
            for p in [root / ("." + tool) / name]
        ]
        if not plan:
            return report
        if "code-scout" in plan:
            _check_writer(root / ".code-scout", locks)
        if not apply:
            return report
        shared.mkdir(mode=0o700, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix=".migration-", dir=shared))
        stage = work / "stage"
        stage.mkdir(mode=0o700)
        for tool, names in plan.items():
            old = root / ("." + tool)
            (work / tool).mkdir(mode=0o700)
            dest = stage / tool
            dest.mkdir(mode=0o700)
            for name in names:
                source = old / name
                if source.is_dir():
                    shutil.copytree(source, dest / name, symlinks=True)
                else:
                    shutil.copy2(source, dest / name, follow_symlinks=False)
                for item, digest in _inventory(dest / name).items():
                    if digest != inventory[old / item.relative_to(dest)]:
                        raise ValueError(f"Copy mismatch {item}")
            if DB in names:
                _snapshot(dest / DB)
            if tool == "code-scout":
                (dest / ".migrated").touch()
        current = {
            item: d
            for tool, names in plan.items()
            for name in names
            for item, d in _inventory(root / ("." + tool) / name).items()
        }
        if current != inventory:
            raise ValueError("Legacy data changed during staging")
        if "code-scout" in plan:
            _check_writer(root / ".code-scout", locks)
        journal = {
            tool: {"names": names, "inode": (stage / tool).stat().st_ino}
            for tool, names in plan.items()
        }
        (work / "plan").write_text(json.dumps(journal))
        work.rename(pending)
        try:
            for tool, names in plan.items():
                target = root.joinpath(*components(tool))
                if os.path.lexists(target):
                    raise FileExistsError(target)
                for name in names:
                    (root / ("." + tool) / name).rename(pending / tool / name)
                (pending / "stage" / tool).rename(target)
            pending.rename(work)
        except BaseException:
            _restore(root, pending)
            raise
        return [*report, f"Originals: {work}"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    try:
        for line in migrate(args.workspace, apply=args.apply) or ["Nothing to migrate"]:
            print(line)
    except (ValueError, OSError, sqlite3.Error) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
