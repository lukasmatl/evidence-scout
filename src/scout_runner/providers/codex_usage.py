"""Read cumulative usage only from the exact Codex exec session for this launch."""

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

from scout_runner.tokens import reported_usage


class SessionUsage:
    def __init__(self, session, workspace, now=None):
        self.session = session
        self.workspace = workspace.resolve()
        self.start = now or datetime.now(UTC)
        self.path = None
        self.offset = 0
        self.usage = None

    def find(self):
        if str(UUID(self.session)) != self.session:
            return None
        home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
        root = (home / "sessions").resolve()
        day = self.start.astimezone().date()
        for delta in (0, -1, 1):
            folder = root / (day + timedelta(days=delta)).strftime("%Y/%m/%d")
            for path in folder.glob(f"rollout-*-{self.session}.jsonl"):
                if not path.is_file() or path.resolve() != path:
                    continue
                with path.open("rb") as stream:
                    record = json.loads(stream.readline(2**20))
                meta = record.get("payload")
                if (
                    record.get("type") == "session_meta"
                    and isinstance(meta, dict)
                    and meta.get("id") == self.session
                    and meta.get("source") == "exec"
                    and Path(meta["cwd"]).resolve() == self.workspace
                ):
                    return path
        return None

    def poll(self):
        try:
            self.path = self.path or self.find()
            if self.path is None or self.path.resolve() != self.path:
                return self.usage
            with self.path.open("rb") as stream:
                stream.seek(self.offset)
                # Skip long tool records without buffering their full contents.
                while line := stream.readline(65536):
                    if not line.endswith(b"\n"):
                        if len(line) < 65536:
                            break
                        self.offset = stream.tell()
                        continue
                    self.offset = stream.tell()
                    if b'"token_count"' not in line:
                        continue
                    try:
                        event = json.loads(line)
                        payload = event["payload"]
                        if (
                            event["type"] == "event_msg"
                            and payload["type"] == "token_count"
                        ):
                            usage = reported_usage(payload["info"]["total_token_usage"])
                            self.usage = usage or self.usage
                    except (KeyError, TypeError, ValueError):
                        continue
        except (OSError, KeyError, TypeError, ValueError, RuntimeError, AttributeError):
            # Usage is optional, including when session persistence is disabled.
            pass
        return self.usage
