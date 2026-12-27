"""Enumerate pinned Python inputs without consulting live sources."""

import ast
import hashlib
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from code_scout.invariant.paths import relative_path
from code_scout.pipeline.inspect import _open_read_only_index
from code_scout.storage import database_path, get_snapshot_payload, list_snapshots
from code_scout.storage.source_revisions import (
    SourceRevision,
    deterministic_source_revision_id,
    get_source_blob,
    get_source_revision,
)


@dataclass(frozen=True)
class Inventory:
    snapshot_id: str
    analyzed: dict[str, tuple[SourceRevision, ast.Module]]
    unavailable: tuple[str, ...]
    unparseable: tuple[str, ...]
    manifest_complete: bool
    retained: dict[str, bytes] = field(default_factory=dict)

    @property
    def complete(self) -> bool:
        return self.manifest_complete and not (self.unavailable or self.unparseable)


def load_snapshot(
    workspace: str, snapshot_id: str, scopes: tuple[str, ...] = (".",)
) -> Inventory:
    if (
        not snapshot_id
        or not snapshot_id.strip()
        or not scopes
        or isinstance(scopes, str)
    ):
        raise ValueError("Explicit snapshot and directories required")
    roots = tuple(map(relative_path, scopes))
    analyzed = {}
    unavailable = []
    unparseable = []
    retained = {}
    with closing(_open_read_only_index(database_path(workspace))) as db:
        db.execute("BEGIN")
        (snapshot,) = [s for s in list_snapshots(db) if s.id == snapshot_id]
        payload = (
            get_snapshot_payload(db, snapshot.content_sha256)
            if snapshot.content_sha256
            else None
        )
        coverage = payload.coverage if payload else {}
        rows = coverage.get("source_manifest")
        if not isinstance(rows, list):
            return Inventory(snapshot_id, {}, (), (), False)
        paths = {}
        repos = set()
        for row in rows:
            path = row["path"]
            repo = row["repository_id"]
            if (
                not isinstance(repo, str)
                or not repo
                or path in paths
                or relative_path(path) in roots
            ):
                raise ValueError("Ambiguous repository or directory scope")
            repos.add(repo)
            revision = None
            digest = row["content_sha256"]
            if digest is not None or row["revision_id"] is not None:
                expected = deterministic_source_revision_id(
                    repository_id=repo, path=path, content_sha256=digest
                )
                if expected != row["revision_id"]:
                    raise ValueError("Invalid manifest revision")
                revision = SourceRevision(expected, repo, path, digest)
            paths[path] = revision
        if len(repos) > 1:
            raise ValueError("Ambiguous repository")
        for path, revision in sorted(paths.items()):
            if not path.endswith(".py") or not any(
                PurePosixPath(path).is_relative_to(root) for root in roots
            ):
                continue
            if revision is None:
                unavailable.append(path)
                continue
            stored = get_source_revision(db, revision.id)
            if stored is not None and stored != revision:
                raise ValueError("Source revision mismatch")
            blob = get_source_blob(db, revision.content_sha256) if stored else None
            if blob is None:
                unavailable.append(path)
                continue
            try:
                tree = ast.parse(blob.bytes.decode("utf-8-sig"), filename=path)
            except (SyntaxError, UnicodeError, RecursionError):
                unparseable.append(path)
            else:
                if hashlib.sha256(blob.bytes).hexdigest() != revision.content_sha256:
                    raise ValueError("Invalid retained bytes")
                retained[path] = blob.bytes
                analyzed[path] = (revision, tree)
    return Inventory(
        snapshot_id,
        analyzed,
        tuple(unavailable),
        tuple(unparseable),
        len(paths) == coverage.get("discovered_files"),
        retained,
    )
