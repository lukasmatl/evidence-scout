"""Reverse a completed create-only equip operation using its exact receipts."""

import fcntl
import os
from pathlib import PurePosixPath

from ..lifecycle.setup_transaction import (
    _image,
    _matches,
    _private_ledger,
    _receipt,
    _record,
    _verify,
    check_expiry,
    reject,
)
from ..utils.scope import Boundaries, digest, identity, path_binding, relative


def _verify_tree(stack, parent, name, ledger, rows):
    handles = {}
    children = {}
    for row in rows:
        path = row["path"]
        if path != ".":
            parts = relative(path)
            children.setdefault(str(PurePosixPath(path).parent), set()).add(parts[-1])
    for row in rows:
        path = row["path"]
        directory = parent if path == "." else handles[str(PurePosixPath(path).parent)]
        leaf = name if path == "." else relative(path)[-1]
        info = _verify(directory, leaf, row)
        if not _matches(ledger, "receipt-" + digest(path), _receipt(row, info)):
            reject("equip-drift", "An installed path lacks its original receipt.")
        if row["action"] == "mkdir":
            handle = stack.directory(directory, leaf)
            handles[path] = handle
            if set(handle.list_names()) != children.get(path, set()):
                reject("equip-drift", "The installed tree contains unmanaged paths.")


def reverse_setup(
    workspace, approval, prepare, *, run_id, checkpoint, report, operation
):
    """Move the entire verified tree to the private journal in one rename.

    The original before-state was absence. Retaining the tree under the private
    ledger preserves its identity across interruption and permits exact replay.
    """
    with Boundaries() as stack:
        root = stack.open_workspace(workspace, depth_limit=True)
        try:
            fcntl.flock(root.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            reject("equip-workspace-locked", "Another publication holds the workspace.")
        plan = prepare(root, stack)
        binding = dict(
            pathSha256=path_binding(root.path), directory=list(identity(root.stat))
        )
        if plan["workspace"] != binding or run_id != plan["sha256"]:
            reject(
                "unknown-equip-run", "Use the original installation run and scope.", 3
            )
        name = f".factory-{operation}-" + run_id
        if root.entry(name) is None:
            reject("unknown-equip-run", "No journal exists for this run.", 3)
        ledger = _private_ledger(stack, root, name)
        rows = []
        for row in sorted(
            plan["directories"] + plan["proposedWrites"], key=lambda row: row["path"]
        ):
            path = row["path"]
            if path != "skills" and not path.startswith("skills/"):
                reject("invalid-equip-plan", "Expected an exact skills path.", 2)
            rows.append(dict(row, path="." if path == "skills" else path[7:]))
        intent = dict(
            version=1,
            operation="equip apply",
            runId=run_id,
            workspace=binding,
            destination="skills",
            writes=rows,
            before=None,
        )
        claim = {"journal": name, "identity": _image(ledger.stat)}
        if not (
            _matches(ledger, "intent.json", intent)
            and _matches(ledger, "complete.json", intent)
            and _matches(root, ".factory-publication-" + digest("skills"), claim)
        ):
            reject("equip-recovery-required", "Complete the original equip run first.")
        report["publication"] = dict(runId=run_id)
        report["writeSet"] = []
        reversal = dict(intent, operation="equip reverse")
        started = _matches(ledger, "reverse-intent.json", reversal)
        complete = _matches(ledger, "reverse-complete.json", reversal)
        parked = ledger.entry("reversed-skills") is not None
        active = root.entry("skills") is not None
        if active == parked or (parked and not started) or (complete and active):
            reject("equip-drift", "The reversal tree is absent or ambiguous.")
        if parked:
            _verify_tree(stack, ledger, "reversed-skills", ledger, rows)
            if not complete:
                _record(ledger, "reverse-complete.json", reversal)
            return "already-reversed" if complete else "reversed"
        _verify_tree(stack, root, "skills", ledger, rows)
        check_expiry(approval)
        if not started:
            _record(ledger, "reverse-intent.json", reversal)
        checkpoint("before-reverse")
        root.check()
        ledger.check()
        os.rename("skills", "reversed-skills", src_dir_fd=root.fd, dst_dir_fd=ledger.fd)
        os.fsync(root.fd)
        os.fsync(ledger.fd)
        report["writeSet"] = [
            dict(row, action="delete" if row["action"] == "create" else "rmdir")
            for row in plan["proposedWrites"] + list(reversed(plan["directories"]))
        ]
        checkpoint("after-reverse")
        _verify_tree(stack, ledger, "reversed-skills", ledger, rows)
        if root.entry("skills") is not None:
            reject("equip-drift", "The skills destination was recreated.")
        _record(ledger, "reverse-complete.json", reversal)
        return "reversed"
