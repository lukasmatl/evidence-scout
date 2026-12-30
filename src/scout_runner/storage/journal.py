"""One private SQLite journal per runner run."""

import fcntl
import json
import os
import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import ExitStack, closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

from scout_runner.policy import Policy, disjoint
from scout_runner.runtime.decisions import Action, Turn, decide
from scout_runner.storage.timing import agent_seconds, elapsed_seconds, pause_intervals
from scout_runner.tokens import by_story, counts

_SCHEMA = """
BEGIN IMMEDIATE;
CREATE TABLE runs(
 id TEXT PRIMARY KEY, workspace TEXT NOT NULL, input_hash TEXT NOT NULL,
 config_hash TEXT NOT NULL, generation INTEGER NOT NULL, started TEXT NOT NULL,
 deadline TEXT NOT NULL, status TEXT NOT NULL, cancel_requested INTEGER DEFAULT 0
 CHECK(cancel_requested IN (0,1)), final_receipt TEXT
) STRICT;
CREATE TABLE stories(
 run_id TEXT REFERENCES runs NOT NULL, story_id TEXT NOT NULL, ordinal INTEGER NOT NULL,
 state TEXT NOT NULL, session_id TEXT, attempt_id TEXT, receipt TEXT,
 input_hashes TEXT NOT NULL,
 spent INTEGER NOT NULL DEFAULT 0 CHECK(spent >= 0), reason TEXT,
 PRIMARY KEY(run_id,story_id), UNIQUE(run_id,ordinal)
) STRICT;
CREATE TABLE turns(
 launch_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, story_id TEXT NOT NULL,
 provider TEXT NOT NULL, version TEXT NOT NULL, request_digest TEXT NOT NULL,
 process_identity TEXT, started TEXT, ended TEXT, provider_session TEXT,
 outcome TEXT, usage TEXT, action TEXT, cost_usd REAL,
 FOREIGN KEY(run_id,story_id) REFERENCES stories, UNIQUE(run_id,story_id,launch_id)
) STRICT;
CREATE TABLE evidence(
 run_id TEXT NOT NULL, story_id TEXT NOT NULL, launch_id TEXT NOT NULL,
 scout_run_id TEXT NOT NULL, candidate_digest TEXT NOT NULL,
 gate_ids TEXT NOT NULL, decision TEXT NOT NULL,
 PRIMARY KEY(run_id,scout_run_id),
 FOREIGN KEY(run_id,story_id,launch_id) REFERENCES turns(run_id,story_id,launch_id)
) STRICT;
CREATE TABLE events(
 run_id TEXT NOT NULL REFERENCES runs, seq INTEGER NOT NULL,
 operation_key TEXT NOT NULL CHECK(length(operation_key)>0),
 version INTEGER NOT NULL, type TEXT NOT NULL, timestamp TEXT NOT NULL,
 payload BLOB NOT NULL CHECK(length(payload)<=65536),
 PRIMARY KEY(run_id,seq), UNIQUE(run_id,operation_key)
) STRICT;
PRAGMA user_version=1;
"""


@dataclass(frozen=True)
class Run:
    input_hash: str
    config_hash: str
    started: str
    deadline: str
    status: str


@dataclass(frozen=True)
class Journal:
    _db: sqlite3.Connection
    run_id: str
    generation: int

    def reserve(
        self,
        story: str,
        launch: UUID,
        policy: Policy,
        turn: Turn,
        version: str,
        digest: str,
        now: datetime,
        *,
        hard_usd: float | None = None,
    ) -> tuple[str, datetime]:
        """Commit intent before dispatch. Decline unsupported USD caps."""
        from dataclasses import replace

        if hard_usd is not None:
            raise ValueError("unsupported hard USD cap")
        with self.transition(str(launch), "launch_intent") as cursor:
            limit = current_limit(cursor, self.run_id)
            if (
                limit
                and cursor.execute(
                    "SELECT count(*) FROM turns WHERE run_id=?", (self.run_id,)
                ).fetchone()[0]
                >= limit
            ):
                raise IterationExhausted
            run = cursor.execute("SELECT * FROM runs").fetchone()
            deadline = min(
                datetime.fromisoformat(run["deadline"]),
                datetime.fromisoformat(run["started"])
                + timedelta(seconds=policy.run_timeout_seconds),
                now + timedelta(seconds=policy.timeout_seconds),
            )
            rows = cursor.execute(
                "SELECT action,outcome FROM turns WHERE run_id=? AND story_id=?",
                (self.run_id, story),
            ).fetchall()
            if any(row["outcome"] == "permission_denied" for row in rows):
                raise ValueError("permission denied")
            if any(row["outcome"] is None for row in rows):
                raise ValueError("unresolved launch")
            if cursor.execute(
                "SELECT 1 FROM turns WHERE run_id=? "
                "AND (outcome IS NULL OR ended IS NULL)",
                (self.run_id,),
            ).fetchone():
                raise ValueError("unresolved launch")
            scope = dict(policy.stories)[story]
            decision = decide(
                replace(
                    turn,
                    providers=scope.providers,
                    launches=len(rows),
                    max_turns=policy.max_turns,
                    investigated=any(
                        row["action"] == Action.INVESTIGATE for row in rows
                    ),
                    cancelled=turn.cancelled or bool(run["cancel_requested"]),
                    time_remaining=now < deadline,
                )
            )
            if decision.provider is None:
                raise ValueError(decision.reason or decision.action.value)
            cursor.execute(
                """INSERT INTO turns(launch_id,run_id,story_id,provider,version,
                request_digest,started,action) VALUES(?,?,?,?,?,?,?,?)""",
                (
                    str(launch),
                    self.run_id,
                    story,
                    decision.provider,
                    version,
                    digest,
                    now.isoformat(),
                    decision.action.value,
                ),
            )
            cursor.execute(
                "UPDATE stories SET spent=? WHERE run_id=? AND story_id=?",
                (len(rows) + 1, self.run_id, story),
            )
        return decision.provider, deadline

    def dispatched(self, launch: UUID, pid: int) -> None:
        with self.transition(f"dispatch.{launch}", "turn.dispatch") as cursor:
            cursor.execute(
                "UPDATE turns SET process_identity=?,started=? "
                "WHERE run_id=? AND launch_id=? "
                "AND process_identity IS NULL AND outcome IS NULL",
                (str(pid), datetime.now(UTC).isoformat(), self.run_id, str(launch)),
            )
            if cursor.rowcount != 1:
                raise ValueError("invalid dispatch")

    def snapshot(self) -> Mapping[str, list[sqlite3.Row]]:
        with self._db:
            self._db.execute("BEGIN")
            return {
                table: self._db.execute(
                    f"SELECT * FROM {table} ORDER BY {order}"
                ).fetchall()
                for table, order in (
                    ("runs", "id"),
                    ("stories", "ordinal"),
                    ("turns", "rowid"),
                    ("evidence", "rowid"),
                    ("events", "seq"),
                )
            }

    @contextmanager
    def transition(
        self, operation_key: str, event_type: str, payload: bytes = b"{}"
    ) -> Iterator[sqlite3.Cursor]:
        """Yield projection writes only after reserving a unique event."""
        with self._db, closing(self._db.cursor()) as cursor:
            cursor.execute("BEGIN IMMEDIATE")
            cursor.execute(
                """
                INSERT INTO events
                SELECT id, (SELECT coalesce(max(seq),0)+1 FROM events WHERE run_id=id),
                       ?, 1, ?, CURRENT_TIMESTAMP, ?
                FROM runs WHERE id=? AND generation=?
            """,
                (operation_key, event_type, payload, self.run_id, self.generation),
            )
            if cursor.rowcount != 1:
                raise RuntimeError("stale writer")
            yield cursor


def _sources(workspace: Path, run_id: str) -> list[Path]:
    home = Path.home().resolve()
    bucket = sha256(os.fsencode(workspace)).hexdigest()
    sources = []
    for base in (
        home / ".evidence-scout/scout-runner",
        home / ".local/state/scout-runner",
    ):
        candidate = base / bucket / f"{run_id}.sqlite"
        if os.path.lexists(candidate):
            if candidate.resolve() != candidate:
                raise ValueError(candidate)
            sources.append(candidate)
    if len(sources) > 1 and sources[0].is_file():
        with closing(
            sqlite3.connect(sources[0].as_uri() + "?mode=ro", uri=True)
        ) as source:
            if source.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' "
                "AND name='import_provenance'"
            ).fetchone():
                if source.execute(
                    "SELECT 1 FROM import_provenance WHERE run_id=? "
                    "AND source_path=? AND workspace=?",
                    (run_id, str(sources[1]), str(workspace)),
                ).fetchone():
                    sources.pop()
    if len(sources) > 1:
        raise ValueError("ambiguous historical journals")
    return sources


def _fence(stack: ExitStack, workspace: Path) -> None:
    # Independent opens also fence reentry within this process.
    for member in (*reversed(workspace.parents), workspace):
        fence = os.open(member, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        stack.callback(os.close, fence)
        mode = fcntl.LOCK_EX if member == workspace else fcntl.LOCK_SH
        fcntl.flock(fence, mode | fcntl.LOCK_NB)


@contextmanager
def _connect(
    workspace: Path,
    run: Run | UUID,
    *,
    root: Path | None = None,
    owner: bool,
    preview: bool = False,
    mutation: bool = False,
    handoff: bool = False,
) -> Iterator[Journal]:
    from scout_core.storage import run_directory, storage_path

    if root is None and workspace.is_symlink():
        raise ValueError(workspace)
    workspace = workspace.resolve(strict=True)
    creating = isinstance(run, Run)
    run_id = str(uuid4() if creating else UUID(str(run)))
    historical = False
    if root is None:
        directory = run_directory(
            workspace, run_id if creating else str(run), create=creating
        )
        path = directory / "journal.sqlite"
        if not creating and not os.path.lexists(path):
            if directory.exists():
                raise FileNotFoundError(path)
            sources = _sources(workspace, run_id)
            if sources:
                path = sources[0]
                directory = path.parent
                historical = True
    else:
        directory = root.resolve() / sha256(os.fsencode(workspace)).hexdigest()
        path = directory / f"{run_id}.sqlite"
        if owner or mutation:
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if directory.is_symlink() or (
        root is not None and directory.is_relative_to(workspace)
    ):
        raise ValueError("state must be outside workspace")
    info = directory.stat()
    if info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError(directory)
    with ExitStack() as stack:
        if owner:
            _fence(stack, workspace)
            local = storage_path("scout-runner", workspace=workspace, create=True)
            marker = local / "active-run"
            # The directory fence serializes startup. Discard crash residue
            # before probes can observe a busy writer with an old run ID.
            marker.unlink(missing_ok=True)
            flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW
            lock = os.open(local / "writer.lock", flags, 0o600)
            stack.callback(os.close, lock)
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        readonly = historical or (not owner and not mutation) or preview
        flags = (os.O_RDONLY if readonly else os.O_RDWR) | os.O_NOFOLLOW
        if creating:
            flags |= os.O_CREAT | os.O_EXCL
        with closing(
            os.fdopen(os.open(path, flags, 0o600), "rb" if readonly else "r+b")
        ) as file:
            if os.fstat(file.fileno()).st_mode & 0o077:
                raise PermissionError(path)
            with closing(
                sqlite3.connect(
                    path.as_uri() + ("?mode=ro" if readonly else "?mode=rw"),
                    uri=True,
                    timeout=5,
                    check_same_thread=not handoff,
                )
            ) as db:
                if preview:
                    db.execute("PRAGMA query_only=ON")
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA foreign_keys=ON")
                with db:
                    if isinstance(run, Run):
                        db.executescript(_SCHEMA)
                        db.execute(
                            """
                            INSERT INTO runs VALUES(?,?,?,?,1,?,?,?,0,NULL)
                        """,
                            (
                                run_id,
                                str(workspace),
                                run.input_hash,
                                run.config_hash,
                                run.started,
                                run.deadline,
                                run.status,
                            ),
                        )
                        db.execute(
                            """
                            INSERT INTO events
                            VALUES(?,1,'run.created',1,'run.created',?,?)
                        """,
                            (run_id, run.started, b'{"verification_store":1}'),
                        )
                    else:
                        if db.execute("PRAGMA user_version").fetchone()[0] != 1:
                            raise ValueError("unsupported schema")
                        if owner and not preview and not historical:
                            db.execute("BEGIN IMMEDIATE")
                            db.execute(
                                """UPDATE runs SET generation=generation+1
                                          WHERE id=? AND workspace=?""",
                                (run_id, str(workspace)),
                            )
                    row = db.execute(
                        "SELECT generation FROM runs WHERE id=? AND workspace=?",
                        (run_id, str(workspace)),
                    ).fetchone()
                    if row is None:
                        raise ValueError("workspace mismatch")
                    if historical and (mutation or owner):
                        raise ValueError("import historical journal before writing")
                if owner:
                    temporary = local / f".active-{uuid4()}"
                    stack.callback(temporary.unlink, missing_ok=True)
                    temporary.write_text(run_id)
                    temporary.replace(marker)
                    stack.callback(marker.unlink, missing_ok=True)
                yield Journal(db, run_id, row[0])


def active_run(workspace: Path, *, root: Path | None = None) -> UUID | None:
    """Trust the run marker only while a writer holds this workspace."""
    from scout_core.storage import storage_path

    workspace = workspace.resolve()
    directory = storage_path("scout-runner", workspace=workspace)
    try:
        with (directory / "writer.lock").open("r") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                run = UUID((directory / "active-run").read_text())
                read_status(workspace, run, root=root)
                return run
    except FileNotFoundError:
        return None
    return None


@contextmanager
def open_journal(
    workspace: Path, run: Run | UUID, *, root: Path | None = None
) -> Iterator[Journal]:
    with _connect(workspace, run, root=root, owner=True) as journal:
        yield journal


def read_status(workspace: Path, run: UUID, *, root: Path | None = None) -> sqlite3.Row:
    with _connect(workspace, run, root=root, owner=False) as journal:
        return journal._db.execute(
            "SELECT * FROM runs WHERE id=?", (journal.run_id,)
        ).fetchone()


def request_cancel(workspace: Path, run: UUID, *, root: Path | None = None) -> None:
    with _connect(workspace, run, root=root, owner=False, mutation=True) as journal:
        with journal._db as db:
            db.execute("BEGIN IMMEDIATE")
            changed = db.execute(
                "UPDATE runs SET cancel_requested=1 WHERE id=? AND cancel_requested=0",
                (journal.run_id,),
            )
            if changed.rowcount:
                db.execute(
                    """INSERT INTO events SELECT ?, max(seq)+1, 'cancel.requested',
                       1, 'cancel.requested', CURRENT_TIMESTAMP, ?
                       FROM events WHERE run_id=?""",
                    (journal.run_id, b"{}", journal.run_id),
                )


def query(workspace: Path, run: UUID, story: str | None, *, after=0, limit=128) -> dict:
    with _connect(workspace, run, root=None, owner=False) as journal:
        snapshot = journal.snapshot()
        from time import time

        from scout_runner.storage.activity import observe

        row = None
        if journal._db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='activity'"
        ).fetchone():
            row = journal._db.execute(
                "SELECT data FROM activity WHERE generation=?", (journal.generation,)
            ).fetchone()
        fragments = []
        if journal._db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='fragments'"
        ).fetchone():
            fragments = [
                dict(record)
                for record in journal._db.execute(
                    "SELECT sequence,launch,stream,fragment,truncated,run_id,story_id "
                    "FROM fragments JOIN turns "
                    "ON launch=launch_id WHERE sequence>? "
                    "AND (? IS NULL OR story_id=?) "
                    "ORDER BY sequence LIMIT ?",
                    (after, story, story, limit),
                )
            ]
    result = dict(snapshot["runs"][0])
    result["output"] = fragments
    now = time()
    result["activity"] = observe(row, result["status"], now)
    if row and result["activity"]["health"] in ("stopped", "stale"):
        now = min(now, json.loads(row[0]).get("heartbeat") or now)
    clock = datetime.fromtimestamp(now, UTC)
    pauses = pause_intervals(snapshot["events"], clock)
    activity = result["activity"]
    if activity["elapsed_seconds"] is not None:
        start = datetime.fromtimestamp(now - activity["elapsed_seconds"], UTC)
        activity["elapsed_seconds"] = elapsed_seconds(start, clock, pauses)
    activity["repo"] = result["workspace"]
    from collections import Counter

    attempts = Counter()
    iterations = []
    count = 0
    for receipt in snapshot["turns"]:
        turn = dict(receipt)
        usage = json.loads(turn["usage"] or "null") or {}
        turn["tokens"] = counts(usage)
        turn["agent_seconds"] = agent_seconds(turn, pauses, clock)
        if (
            not usage
            and not turn["ended"]
            and activity["health"] == "alive"
            and activity.get("token_launch") == turn["launch_id"]
        ):
            turn["tokens"] = activity["tokens"]
        attempts[turn["story_id"]] += 1
        confirmed = (
            turn["process_identity"]
            or turn["outcome"]
            or turn["usage"]
            or turn["cost_usd"] is not None
        )
        if not confirmed:
            turn.update(iteration=None, attempt=attempts[turn["story_id"]])
            iterations.append(turn)
            continue
        count += 1
        turn.update(iteration=count, attempt=attempts[turn["story_id"]])
        iterations.append(turn)
    numbers = {turn["launch_id"]: turn["iteration"] for turn in iterations}
    for fragment in fragments:
        fragment["iteration"] = numbers.get(fragment["launch"])
    result["iterations"] = count
    result["agent_seconds"] = sum(t["agent_seconds"] for t in iterations)
    result["iteration_gap"] = any(
        row["spent"] != attempts[row["story_id"]] for row in snapshot["stories"]
    ) or any(
        row["iteration"] is None
        or not row["started"]
        or not row["ended"]
        or not row["outcome"]
        for row in iterations
    )
    for table in ("stories", "turns", "evidence"):
        result[table] = [
            dict(row)
            for row in (iterations if table == "turns" else snapshot[table])
            if story is None or row["story_id"] == story
        ]
    result["story_tokens"] = by_story(result["turns"])
    if story and not result["stories"]:
        raise ValueError(f"unknown story {story}")
    result["sequence"] = len(snapshot["events"])
    for event in snapshot["events"]:
        if event["type"] == "inputs":
            inputs = json.loads(event["payload"])
            result["prd_path"] = inputs.get("prd_path")
            result["caps"] = inputs.get("caps", "")
            result["default_provider"] = inputs.get("default_provider", "default")
            result["choice"] = inputs.get("choice")
            result["iteration_limit"] = inputs.get("iterations", 0)
            result["inherited"] = inputs.get("inherited", [])
            if "queue" in inputs:
                result["repositories"] = inputs.get("repositories", {})
                result["queue"] = inputs["queue"]
                result["prd_rows"] = inputs.get("stories", [])
                from .report import progress

                result["blockers"] = inputs["blockers"]
        if event["type"].startswith("budget."):
            result["iteration_limit"] = json.loads(event["payload"])["iterations"]
    if "queue" in result:
        result["progress"] = progress(
            inputs, snapshot["stories"], count, result["iteration_limit"]
        )
    turns = result["turns"]
    costs = [row["cost_usd"] for row in turns if row["cost_usd"] is not None]
    result.update(
        active_provider=next(
            (row["provider"] for row in turns if not row["ended"]), None
        ),
        spend_coverage=dict(reported=len(costs), total=len(turns)),
        cost_usd=sum(costs) if costs and len(costs) == len(turns) else None,
        blocked_reason=next(
            (row["reason"] for row in result["stories"] if row["reason"]), None
        ),
    )
    return result


@contextmanager
def schedule(
    assignments: tuple[tuple[Path, Run, int], ...],
    *,
    workers: int,
    turn_budget: int,
    root: Path | None = None,
) -> Iterator[tuple[Journal, ...]]:
    """Each journal belongs to one worker until all workers join under the locks."""
    if not 0 < len(assignments) <= workers:
        raise ValueError("worker limit exceeded")
    if (
        any(turns <= 0 for _, _, turns in assignments)
        or sum(turns for _, _, turns in assignments) > turn_budget
    ):
        raise ValueError("turn budget exceeded")
    disjoint(tuple(path.resolve(strict=True) for path, _, _ in assignments), "jobs")
    with ExitStack() as stack:
        yield tuple(
            stack.enter_context(
                _connect(workspace, run, root=root, owner=True, handoff=True)
            )
            for workspace, run, _ in assignments
        )


class IterationExhausted(Exception):
    pass


def current_limit(db, run_id):
    import json

    row = db.execute(
        """SELECT payload FROM events WHERE run_id=?
        AND (type='inputs' OR type LIKE 'budget.%') ORDER BY seq DESC LIMIT 1""",
        (run_id,),
    ).fetchone()
    return json.loads(row[0]).get("iterations", 0) if row else 0


def adjusted_limit(limit, started, delta):
    return max(1, started, limit + delta) if limit else 0


def adjust(workspace, run, delta, delivery, *, limit=None):
    import json

    with _connect(workspace, run, root=None, owner=False, mutation=True) as journal:
        with journal._db as db:
            db.execute("BEGIN IMMEDIATE")
            old = current_limit(db, journal.run_id)
            key = f"budget.{delivery}"
            if db.execute(
                "SELECT 1 FROM events WHERE run_id=? AND type=?", (journal.run_id, key)
            ).fetchone():
                return None
            last = db.execute(
                """SELECT type FROM events WHERE run_id=? AND type NOT LIKE 'budget.%'
                AND type NOT IN ('paused','pause.requested','resumed')
                ORDER BY seq DESC LIMIT 1""",
                (journal.run_id,),
            ).fetchone()
            started = db.execute(
                "SELECT count(*) FROM turns WHERE run_id=?", (journal.run_id,)
            ).fetchone()[0]
            if limit is None:
                new = adjusted_limit(old, started, delta)
            else:
                if type(limit) is not int or limit < 0:
                    raise ValueError("Iterations must be nonnegative")
                if limit and limit < started:
                    raise ValueError(f"Already reserved {started} iterations")
                new = limit
                delta = new - old
            payload = dict(old=old, iterations=new, delta=delta)
            state = db.execute("SELECT * FROM runs").fetchone()
            if (
                old
                and (new == 0 or new > old)
                and started >= old
                and state["status"] == "active"
                and last[0] in ("accepted", "repair.ready")
                and not state["cancel_requested"]
            ):
                payload["continue"] = True
            if not old and limit is None:
                payload["reason"] = "Unlimited ignores adjustments"
            db.execute(
                """INSERT INTO events SELECT ?, max(seq)+1, ?, 1, ?,
                       CURRENT_TIMESTAMP, ? FROM events WHERE run_id=?""",
                (
                    journal.run_id,
                    key,
                    key,
                    json.dumps(payload).encode(),
                    journal.run_id,
                ),
            )
            return payload


def pause_control(journal, action):
    with journal._db as db:
        db.execute("BEGIN IMMEDIATE")
        status, cancelled = db.execute(
            "SELECT status,cancel_requested FROM runs"
        ).fetchone()
        if cancelled:
            return "cancelled"
        last = db.execute(
            "SELECT type FROM events WHERE type IN ('dispatch.started','accepted',"
            "'paused','resumed') ORDER BY seq DESC LIMIT 1"
        ).fetchone()
        busy = last and last[0] == "dispatch.started"
        if action == "request" and status == "active":
            transition = "pause.requested" if busy else "paused"
        elif action == "suspend" and status == "pause.requested":
            transition = "suspended"
        elif action == "continue" and status == "suspended":
            transition = "continued"
        elif action == "boundary" and status == "pause.requested":
            transition = "paused"
        elif action == "boundary" and status == "active":
            transition = "dispatch.started"
        elif action == "resume" and status == "paused":
            transition = "resumed"
        else:
            return status
        status = (
            "active"
            if transition in ("resumed", "continued", "dispatch.started")
            else transition
        )
        db.execute("UPDATE runs SET status=?", (status,))
        db.execute(
            """INSERT INTO events SELECT ?, max(seq)+1, ?, 1, ?,
               ?, ? FROM events WHERE run_id=?""",
            (
                journal.run_id,
                str(uuid4()),
                transition,
                datetime.now(UTC).isoformat(),
                b"{}",
                journal.run_id,
            ),
        )
        return status


def continue_live(workspace, run):
    if active_run(workspace) != run:
        raise ValueError("No live controller for this run")
    with _connect(workspace, run, root=None, owner=False, mutation=True) as journal:
        if pause_control(journal, "continue") != "active":
            raise ValueError("Run is not suspended")


def request_pause(workspace, run):
    with _connect(workspace, run, root=None, owner=False, mutation=True) as journal:
        pause_control(journal, "request")


def _verify_import(db: sqlite3.Connection, workspace: Path, run: UUID) -> None:
    if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise ValueError("journal integrity check failed")
    if db.execute("SELECT id, workspace FROM runs").fetchall() != [
        (str(run), str(workspace))
    ]:
        raise ValueError("run or workspace mismatch")
    if db.execute("PRAGMA user_version").fetchone() != (1,):
        raise ValueError("unsupported schema")


def migrate_run(workspace: Path, run: UUID, *, apply: bool = False) -> str:
    from tempfile import TemporaryDirectory

    from scout_core.storage import run_directory, storage_path

    if workspace.is_symlink():
        raise ValueError(workspace)
    workspace = workspace.resolve(strict=True)
    with ExitStack() as stack:
        _fence(stack, workspace)
        local = storage_path("scout-runner", workspace=workspace, create=apply)
        sources = _sources(workspace, str(run))
        if not sources:
            raise FileNotFoundError(f"No historical journal for {run}")
        source = sources[0]
        for directory in (local, source.parent):
            lock = directory / "writer.lock"
            if os.path.lexists(lock):
                fd = os.open(lock, os.O_RDONLY | os.O_NOFOLLOW)
                stack.callback(os.close, fd)
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for path in (source.parent, source):
            info = path.stat()
            if info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise PermissionError(path)
        db = stack.enter_context(
            closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=0))
        )
        _verify_import(db, workspace, run)
        destination = run_directory(workspace, run) / "journal.sqlite"
        if destination.parent.exists():
            if destination.is_symlink() or not destination.is_file():
                raise FileExistsError(destination)
            with closing(
                sqlite3.connect(destination.as_uri() + "?mode=ro", uri=True)
            ) as existing:
                _verify_import(existing, workspace, run)
                if list(existing.iterdump()) != list(db.iterdump()):
                    raise FileExistsError(destination)
            return "Already imported"
        if not apply:
            return f"Would import {source} to {destination}"
        runs = storage_path("scout-runner", "runs", workspace=workspace, create=True)
        with TemporaryDirectory(dir=runs) as staging:
            staged = Path(staging) / destination.name
            staged.touch(mode=0o600)
            with closing(sqlite3.connect(staged)) as copy:
                db.backup(copy)
                _verify_import(copy, workspace, run)
            Path(staging).rename(destination.parent)
        return f"Imported {destination}"


def verification_directory(snapshot):
    """Legacy journals used Code Scout's default store."""
    binding = json.loads(snapshot["events"][0]["payload"])
    if "verification_store" not in binding:
        return None
    if binding["verification_store"] != 1:
        raise ValueError("unsupported verification store")
    from scout_core.storage import storage_path

    run = snapshot["runs"][0]
    return storage_path(
        "scout-runner",
        "runs",
        str(UUID(run["id"])),
        "verification",
        workspace=Path(run["workspace"]),
        create=True,
    )
