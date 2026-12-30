"""Advisory telemetry. Only the journal owner starts a publisher."""

import json
import os
import re
import sqlite3
import time
import unicodedata
from collections import deque
from contextlib import closing
from threading import Event, RLock, Thread

from code_scout.verification.execution import activity_listener
from code_scout.verification.store import StreamingRedactor


def observe(row, status, now, connected=True):
    data = json.loads(row[0]) if row else {}
    beat = data.get("heartbeat")
    if status not in ("active", "pause.requested", "suspended"):
        health = "finished"
    elif data.get("phase") == "stopped":
        health = "stopped"
    elif not connected or beat is None:
        health = "disconnected"
    elif now - beat > 15:
        health = "stale"
    else:
        health = "alive"
    if health != "alive":
        data.update(command=None, phase=health, story=None, provider=None)
    start = data.pop("since", now)
    data.update(
        heartbeat=beat,
        health=health,
        elapsed_seconds=max(0, now - start) if health == "alive" else None,
        last_output=data.get("last_output"),
    )
    return data


class Activity:
    def __init__(self, journal, clock=time.time):
        from scout_runner.execution.pause import LivePause

        self.pause = LivePause(journal)
        self.path = journal._db.execute("PRAGMA database_list").fetchone()[2]
        self.generation = journal.generation
        self.clock = clock
        self.lock = RLock()
        self.pending = []
        self.provider = deque(maxlen=256)
        self.launch = None
        self.hidden = tuple(
            value
            for key, value in os.environ.items()
            if re.search("KEY|TOKEN|PASSWORD|SECRET|CREDENTIAL|AUTH", key.upper())
            and value
        )
        self.stop = Event()
        self.thread = Thread(target=self.pulse)
        self.data = {}
        with closing(sqlite3.connect(self.path)) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS activity("
                "generation INTEGER PRIMARY KEY, data TEXT)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS fragments("
                "sequence INTEGER PRIMARY KEY AUTOINCREMENT, launch TEXT, "
                "stream TEXT, fragment TEXT, truncated INTEGER)"
            )
        self.set("controller")

    def begin(self, launch):
        with self.lock:
            self.pending.extend(self.provider)
            self.provider.clear()
            self.launch = str(launch)
            self.remaining = 128
            self.cut = False

    def stream(self, name, secrets=()):
        launch = self.launch
        redactor = StreamingRedactor(self.hidden + secrets)
        escape = ""

        def write(chunk):
            nonlocal escape
            self.output()
            if not launch or (self.cut and name != "provider"):
                return
            clean = bytearray()
            for byte in chunk:
                if escape == "start":
                    escape = {91: "csi", 93: "osc"}.get(byte, "")
                elif escape == "csi":
                    if 64 <= byte <= 126:
                        escape = ""
                elif escape == "osc":
                    if byte == 7:
                        escape = ""
                    elif byte == 27:
                        escape = "end"
                elif escape == "end":
                    escape = "" if byte == 92 else "osc"
                elif byte == 27:
                    escape = "start"
                elif byte >= 32 or byte in (9, 10):
                    clean.append(byte)
            # A prompt is one complete, bounded stdin packet. Keep UTF-8 and
            # credential matches intact without consuming the output budget.
            size = max(1, len(clean)) if name == "prompt" else 1024
            for i in range(0, len(clean), size):
                raw = redactor.feed(bytes(clean[i : i + size]))
                if name == "prompt":
                    raw += redactor.finish()
                safe = raw.decode(errors="replace")
                safe = "".join(
                    c
                    for c in safe
                    if c in "\n\t" or not unicodedata.category(c).startswith("C")
                )
                safe = re.sub(
                    r"(?i)(?:sk-|ghp_|bearer |"
                    r"(?:password|token|secret|api_key)[:=] *)\S+",
                    "[REDACTED]",
                    safe,
                )
                with self.lock:
                    if launch != self.launch or (self.cut and name != "provider"):
                        return
                    if safe:
                        if name == "provider":
                            self.provider.append((launch, name, safe, 0))
                            continue
                        if name == "prompt":
                            self.pending.append((launch, name, safe, 0))
                            continue
                        self.cut = self.remaining == 0
                        self.pending.append(
                            (launch, name, "" if self.cut else safe, int(self.cut))
                        )
                        self.remaining -= 1

        return write

    def publish(self):
        with self.lock:
            batch, self.pending = self.pending, []
            batch.extend(self.provider)
            self.provider.clear()
        with closing(sqlite3.connect(self.path)) as db, db:
            if batch:
                db.executemany(
                    "INSERT INTO fragments(launch,stream,fragment,truncated) "
                    "SELECT ?,?,?,? FROM runs WHERE generation=?",
                    [(*item, self.generation) for item in batch],
                )
                for launch in {item[0] for item in batch if item[1] == "provider"}:
                    # Keep following live output even after a noisy tool call.
                    db.execute(
                        "DELETE FROM fragments WHERE launch=? AND stream='provider' "
                        "AND sequence < (SELECT sequence FROM fragments WHERE "
                        "launch=? AND stream='provider' ORDER BY sequence DESC "
                        "LIMIT 1 OFFSET 255)",
                        (launch, launch),
                    )
                db.commit()

            db.execute(
                "INSERT OR REPLACE INTO activity SELECT generation, ? "
                "FROM runs WHERE generation=?",
                (json.dumps(self.data), self.generation),
            )

    def set(self, phase, story=None, provider=None, command=None):
        self.data = dict(
            phase=phase,
            story=story,
            provider=provider,
            command=command,
            since=self.clock(),
            heartbeat=self.clock(),
        )
        self.publish()

    def output(self):
        self.data["last_output"] = self.clock()

    def gate(self, gate):
        if gate:
            self.set("test", self.data["story"], command=gate.id)
        else:
            self.set("verification", self.data["story"])

    def pulse(self):
        while not self.stop.wait(0.5):
            self.data["heartbeat"] = self.clock()
            self.publish()

    def __enter__(self):
        self.token = activity_listener.set(self)
        self.thread.start()
        return self

    def __exit__(self, *exc):
        activity_listener.reset(self.token)
        self.stop.set()
        self.thread.join()
        self.set("stopped")
