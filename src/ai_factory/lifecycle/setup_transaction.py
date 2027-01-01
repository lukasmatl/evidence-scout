"""Approved create-only setup publication and private recovery receipts."""

import fcntl
import os
import re
import stat
import time
from pathlib import PurePosixPath

from ..initialization.init_plan import write_manifest
from ..utils.scope import (
    DEFAULT_CENTER,
    Boundaries,
    ScopeError,
    digest,
    identity,
    path_binding,
    relative,
)
from ..utils.serialization import encode

LIMIT = 256 * 1024


def reject(code, message, exit_code=5):
    raise ScopeError(code, message, exit_code)


def check_expiry(approval):
    expiry = approval.get("expiresAt")
    if type(expiry) is not int or not time.time() < expiry <= 2**53 - 1:
        operation = approval.get("operation", "init apply").split()[0]
        reject(
            f"{operation}-approval-expired",
            f"Provide a current {operation} approval.",
            3,
        )


def authorize_init(root, envelope, approval, current_plan):
    """Validate the preview and independently refreshed plan before any writes."""
    body = approval
    if body.get("issuer") != "fixture-owner":
        reject("untrusted-init-approval", "Check the local approval issuer.", 2)
    plan = envelope.get("plan")
    if (
        envelope.get("schemaVersion") != 1
        or envelope.get("command") != "init plan"
        or envelope.get("exitCode") != 0
        or not isinstance(plan, dict)
        or plan.get("version") != 1
        or body.get("version") != 1
        or plan.get("sha256")
        != digest(encode({k: v for k, v in plan.items() if k != "sha256"}))
    ):
        reject("invalid-init-plan", "Use a completed, digest-bound preview.", 2)
    binding = dict(
        pathSha256=path_binding(root.path), directory=list(identity(root.stat))
    )
    destination = plan.get("destination")
    if (
        not isinstance(destination, str)
        or (
            destination != DEFAULT_CENTER
            and not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", destination)
        )
        or body.get("operation") != "init apply"
        or body.get("planSha256") != plan["sha256"]
        or encode(plan.get("workspace")) != encode(binding)
        or any(
            encode(body.get(k)) != encode(plan.get(k))
            for k in ("workspace", "workspaceId", "destination", "inputs")
        )
    ):
        reject("init-approval-scope", "Approval scope or inputs differ.", 2)
    if encode(body.get("writeSet")) != encode(plan.get("writeSet")):
        reject("init-approval-write-set", "Approval write set differs.", 2)
    sources = body.get("documents")
    if (
        not isinstance(sources, dict)
        or set(sources) != {"assessment", "mapping", "design"}
        or any(not isinstance(v, str) or not v for v in sources.values())
    ):
        reject("invalid-init-approval", "Bind the private input documents.", 2)
    check_expiry(body)
    if callable(current_plan):
        current_plan = current_plan(plan, sources)
    if encode(current_plan) != encode(plan):
        reject("stale-init-plan", "Refresh the reviewed plan.", 3)
    files = plan["files"] + plan["git"]["files"]
    rows = write_manifest(files, plan["git"]["directories"])
    if encode(rows) != encode(plan["writeSet"]):
        reject(
            "invalid-init-plan", "Rendered tree differs from the approved writes.", 2
        )
    if any(len(row["content"].encode()) > LIMIT for row in files):
        reject("journal-limit", "Approved file exceeds supported size.", 2)
    return plan


def _record(directory, name, data):
    raw = encode(data)
    if len(raw) > LIMIT:
        reject("journal-limit", "Journal document exceeds supported size.")
    directory.write_new(name, raw, 0o600, fixed_mode=True)
    os.fsync(directory.fd)


def _matches(directory, name, data):
    if directory.entry(name) is None:
        return False
    raw, info = directory.read(name, LIMIT, single_link=True)
    if raw != encode(data) or stat.S_IMODE(info.st_mode) != 0o600:
        reject("journal-conflict", "Private journal receipt differs.")
    return True


def _image(info):
    return [str(value) for value in identity(info)]


def _receipt(row, info):
    return {"write": row, "identity": _image(info), "before": None}


def _verify(parent, name, row, links=1):
    info = parent.entry(name)
    if info is None or stat.S_IMODE(info.st_mode) != row["mode"]:
        reject("init-drift", "Approved path is absent or has changed mode.")
    if row["action"] == "mkdir":
        if not stat.S_ISDIR(info.st_mode):
            reject("init-drift", "Approved directory was replaced.")
    else:
        raw, info = parent.read(name, LIMIT)
        if info.st_nlink != links or digest(raw) != row["sha256"]:
            reject("init-drift", "Approved file has changed.")
    return info


def _private_ledger(stack, root, name):
    ledger = stack.directory(root, name)
    if (
        stat.S_IMODE(ledger.stat.st_mode) != 0o700
        or ledger.stat.st_uid != os.geteuid()
        or ledger.stat.st_dev != root.stat.st_dev
    ):
        reject(
            "unsafe-init-journal",
            "Use a private journal on the destination filesystem.",
        )
    return ledger


def _mkdir(stack, parent, name, mode):
    parent.mkdir(name, mode)
    result = stack.directory(parent, name)
    os.fchmod(result.fd, mode)
    os.fsync(result.fd)
    os.fsync(parent.fd)
    return result


def _check_publication_expiry(approval):
    if approval is not None:
        check_expiry(approval)


def _publish(stack, root, ledger, plan, approval, checkpoint, recovery, writes):
    plan_operation = approval["operation"] if approval else "init apply"
    operation = plan_operation.split()[0]
    rows = plan["writeSet"]
    contents = plan["contents"]
    destination = plan["destination"]
    intent = dict(
        version=1,
        operation=plan_operation,
        runId=plan["sha256"],
        workspace=plan["workspace"],
        destination=destination,
        writes=rows,
        before=None,
    )
    if not _matches(ledger, "intent.json", intent):
        if recovery:
            reject("journal-conflict", "The publication intent is missing.")
        _record(ledger, "intent.json", intent)
    shared = rows[0]["action"] == "retain" and destination == ".agents"
    pointer = ".factory-publication-" + digest(
        plan["sha256"] if shared else destination
    )
    claim = {"journal": ledger.path.name, "identity": _image(ledger.stat)}
    if destination == DEFAULT_CENTER:
        root = stack.directory(root, ".evidence-scout")
        destination = "factory"
    internal = ledger.parent.path == root.path / destination
    if not _matches(root, pointer, claim):
        if (
            operation == "init"
            and plan["destination"] == DEFAULT_CENTER
            and root.entry(destination) is not None
        ):
            empty = stack.directory(root, destination)
            info = _verify(root, destination, rows[0])
            if set(empty.list_names()) != ({ledger.path.name} if internal else set()) or identity(info) != identity(empty.stat):
                reject(
                    "init-destination-occupied",
                    "Destination changed or contains files.",
                    2,
                )
            _record(ledger, "receipt-" + digest("."), _receipt(rows[0], info))
        elif not shared and root.entry(destination) is not None:
            reject(f"{operation}-destination-occupied", "Destination is occupied.", 2)
        _record(root, pointer, claim)
    for name in ledger.list_names():
        if name.startswith("stage-"):
            stack.directory(ledger, name)
    checkpoint("after-journal")
    _check_publication_expiry(approval)

    existing_destination = root.entry(destination) is not None
    if (
        existing_destination
        and not shared
        and ledger.entry("receipt-" + digest(".")) is None
    ):
        reject(f"{operation}-destination-occupied", "Destination is occupied.", 2)
    handles = {}
    missing = []
    children = {}
    for row in rows:
        path = row["path"]
        if path != ".":
            children.setdefault(str(PurePosixPath(path).parent), set()).add(
                PurePosixPath(path).name
            )
    if internal:
        children.setdefault(".", set()).add(ledger.path.name)
    for row in rows:
        path = row["path"]
        receipt = "receipt-" + digest(path)
        staged = "leaf-" + digest(path)
        parent = root if path == "." else handles.get(str(PurePosixPath(path).parent))
        name = destination if path == "." else relative(path)[-1]
        info = parent.entry(name) if parent else None
        if row["action"] == "retain":
            directory = stack.directory(parent, name)
            if list(identity(directory.stat)) != row["identity"]:
                reject("equip-drift", "Shared directory changed.")
            handles[path] = directory
            continue
        prepared = ledger.entry(staged)
        recorded = ledger.entry(receipt)
        if info is None:
            if prepared or recorded:
                reject("init-drift", "A prepared or published path is missing.")
            missing.append(row)
            continue
        owned_link = prepared is not None and identity(prepared) == identity(info)
        if prepared is not None and not owned_link:
            reject("publication-file-conflict", "Private staged file differs.")
        try:
            info = _verify(parent, name, row, 2 if owned_link else 1)
        except ScopeError:
            if owned_link:
                reject("publication-file-conflict", "Published file has changed.")
            raise
        if not _matches(ledger, receipt, _receipt(row, info)) and not owned_link:
            reject("init-drift", "Existing path has no publication receipt.")
        if owned_link:
            if row["action"] != "create":
                reject("journal-conflict", "Unexpected directory staging receipt.")
            if not recorded:
                _record(ledger, receipt, _receipt(row, info))
            ledger.check()
            os.unlink(staged, dir_fd=ledger.fd)
            os.fsync(ledger.fd)
        if row["action"] == "mkdir":
            directory = stack.directory(parent, name)
            handles[path] = directory
            if set(directory.list_names()) - children.get(path, set()):
                if internal and path == "." and not _matches(ledger, "complete.json", intent):
                    reject("init-destination-occupied", "Destination contains unexpected files.", 2)
                reject("init-drift", "Destination contains unapproved paths.")

    complete = _matches(ledger, "complete.json", intent)
    if complete:
        if missing:
            reject("init-drift", "Completed publication has missing paths.")
        return "already-published"
    checkpoint("before-publish")
    _check_publication_expiry(approval)
    for row in missing:
        _check_publication_expiry(approval)
        path = row["path"]
        parent = root if path == "." else handles[str(PurePosixPath(path).parent)]
        name = destination if path == "." else relative(path)[-1]
        receipt = "receipt-" + digest(path)
        if row["action"] == "mkdir":
            directory = _mkdir(stack, parent, name, row["mode"])
            handles[path] = directory
            _record(ledger, receipt, _receipt(row, directory.stat))
        else:
            staged = "leaf-" + digest(path)
            ledger.write_new(staged, contents[path], row["mode"], fixed_mode=True)
            prepared = _verify(ledger, staged, row)
            os.fsync(ledger.fd)
            ledger.check()
            parent.check()
            os.link(
                staged,
                name,
                src_dir_fd=ledger.fd,
                dst_dir_fd=parent.fd,
                follow_symlinks=False,
            )
            os.fsync(parent.fd)
            info = _verify(parent, name, row, 2)
            if identity(prepared) != identity(info):
                reject("publication-file-conflict", "Published file was replaced.")
            _record(ledger, receipt, _receipt(row, info))
            os.unlink(staged, dir_fd=ledger.fd)
            os.fsync(ledger.fd)
        writes.append(row)
        if row["action"] == "create":
            checkpoint("during-publish")
    checkpoint("after-publish")
    for row in rows:
        path = row["path"]
        parent = root if path == "." else handles[str(PurePosixPath(path).parent)]
        name = destination if path == "." else relative(path)[-1]
        if row["action"] == "retain":
            handles[path].check()
            continue
        info = _verify(parent, name, row)
        if not _matches(ledger, "receipt-" + digest(path), _receipt(row, info)):
            reject("journal-conflict", "Publication receipt is missing.")
        if row["action"] == "mkdir":
            if set(handles[path].list_names()) != children.get(path, set()):
                reject("init-drift", "Destination contains unapproved paths.")
    _check_publication_expiry(approval)
    _record(ledger, "complete.json", intent)
    return (
        "already-published"
        if existing_destination and operation == "init" and not internal
        else "published"
    )


def publish_init(
    workspace,
    envelope,
    approval,
    current_plan,
    *,
    run_id=None,
    checkpoint=lambda point: None,
    report=None,
):
    """Publish a validated preview; explicit recovery is required for pending runs.

    The caller supplies a freshly rendered plan from the approved input documents.
    An ambiguous crash state is held for inspection, preserving all existing files.
    """

    def prepare(root, stack):
        plan = authorize_init(root, envelope, approval, current_plan)
        files = plan["files"] + plan["git"]["files"]
        return dict(
            plan, contents={row["path"]: row["content"].encode() for row in files}
        )

    return publish_setup(
        workspace,
        approval,
        prepare,
        run_id=run_id,
        checkpoint=checkpoint,
        report=report,
        operation="init",
    )


def publish_setup(
    workspace, approval, prepare, *, run_id, checkpoint, report, operation
):
    with Boundaries() as stack:
        root = stack.open_workspace(workspace, depth_limit=operation == "equip")
        try:
            fcntl.flock(root.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            reject(
                f"{operation}-workspace-locked",
                "Another publication holds the workspace.",
            )
        plan = prepare(root, stack)
        expected = plan["sha256"]
        if run_id is not None and run_id != expected:
            reject(
                f"unknown-{operation}-run", "Use the run ID belonging to the plan.", 3
            )
        name = f".factory-{operation}-" + expected
        target_parent = root
        target = plan["destination"]
        if target == DEFAULT_CENTER:
            if root.entry(".evidence-scout") is None:
                _mkdir(stack, root, ".evidence-scout", 0o755)
            target_parent = stack.directory(root, ".evidence-scout")
            target = "factory"
        writes = []
        journal_parent = root
        if operation == "init" and plan["destination"] == DEFAULT_CENTER and root.entry(name) is None:
            if target_parent.entry(target) is None:
                if run_id is not None:
                    reject("unknown-init-run", "No journal exists for this run.", 3)
                _mkdir(stack, target_parent, target, plan["writeSet"][0]["mode"])
                writes.append(plan["writeSet"][0])
            journal_parent = stack.directory(target_parent, target)
        exists = journal_parent.entry(name) is not None
        if not exists:
            if run_id is not None:
                reject(f"unknown-{operation}-run", "No journal exists for this run.", 3)
            if (
                not (operation == "equip" and plan["destination"] == ".agents")
                and target_parent.entry(target) is not None
                and not (
                    operation == "init"
                    and plan["destination"] == DEFAULT_CENTER
                    and not stack.directory(target_parent, target).list_names()
                )
            ):
                reject(
                    f"{operation}-destination-occupied", "Destination is occupied.", 2
                )
            _mkdir(stack, journal_parent, name, 0o700)
        if report is not None:
            report["publication"] = dict(
                runId=expected, destination=plan["destination"], execution="disabled"
            )
            report["writeSet"] = writes
        ledger = _private_ledger(stack, journal_parent, name)
        if operation == "equip" and ledger.entry("reverse-intent.json") is not None:
            reject("equip-reversal-started", "The installation has entered reversal.")
        if exists and run_id is None and ledger.entry("complete.json") is None:
            reject(
                f"{operation}-recovery-required", "Recover using the approved run ID."
            )
        try:
            return _publish(
                stack,
                root,
                ledger,
                plan,
                approval,
                checkpoint,
                run_id is not None,
                writes,
            )
        except FileExistsError as exc:
            raise ScopeError(
                "publication-conflict", "A publication path is occupied.", 5
            ) from exc
