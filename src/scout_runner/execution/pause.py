"""Suspend only a fresh local session owned by this controller."""

import os
import signal
import time

from scout_runner.storage.journal import pause_control


class LivePause:
    def __init__(self, journal):
        self.journal = journal
        self.stopped = None

    def poll(self, child=None):
        """Return the controller state. Never signal a PID loaded from disk."""
        status, cancelled = self.journal._db.execute(
            "SELECT status, cancel_requested FROM runs"
        ).fetchone()
        if cancelled:
            return "cancelled"
        if status == "pause.requested":
            if child is not None and self.stopped is None:
                if child.returncode is not None:
                    return status
                pid = child.pid
                try:
                    if pid <= 1 or pid == os.getpgrp() or os.getpgid(pid) != pid:
                        raise ValueError("unexpected child process group")
                    os.killpg(pid, signal.SIGSTOP)
                except ProcessLookupError:
                    return status
                self.stopped = child
            status = pause_control(self.journal, "suspend")
        if status == "active":
            self.release()
        return status

    def release(self):
        child, self.stopped = self.stopped, None
        if child is not None and child.returncode is None:
            try:
                if os.getpgid(child.pid) == child.pid:
                    os.killpg(child.pid, signal.SIGCONT)
            except ProcessLookupError:
                pass

    def before_launch(self):
        while (status := self.poll()) == "suspended":
            time.sleep(0.1)
        return status != "cancelled"
