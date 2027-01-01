"""Read-only inspection of native setup journals and Command Center inputs."""

import fcntl
import json
import os
import re
import stat
from pathlib import Path, PurePosixPath

from ..equip.equip_plan import render
from ..equip.equip_reverse import _verify_tree
from ..initialization.init_plan import validate_ofs
from ..planning.design import indexed, logical
from ..resources.asset_store import AssetError, verify_assets
from ..utils.diagnostics import diagnostic
from ..utils.scope import (
    Boundaries,
    ScopeError,
    digest,
    identity,
    path_binding,
    relative,
)
from ..utils.serialization import encode, parse_json
from .setup_transaction import LIMIT, _image, _matches, _private_ledger

CORE = (
    "ownership.json",
    "workspace.json",
    "design.json",
    "factory.yaml",
    "workers/foreman/worker.md",
    "FACTORY.md",
    "knowledge/README.md",
    "governance/gates.json",
)
SHA = r"[a-f0-9]{64}"
UUID = r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}"
ERRORS = (OSError, ValueError, TypeError, KeyError, RecursionError)


def read_local(root, path):
    with Boundaries() as stack:
        parts = relative(path)
        parent = root
        for part in parts[:-1]:
            if parent.entry(part) is None:
                raise FileNotFoundError(path)
            parent = stack.directory(parent, part)
        return parent.read(parts[-1], LIMIT)[0]


def document(root, path):
    value = parse_json(read_local(root, path).decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("Expected object")
    return value


def private_document(root, name):
    raw, info = root.read(name, LIMIT, single_link=True)
    value = parse_json(raw.decode("utf-8"))
    if (
        not isinstance(value, dict)
        or raw != encode(value)
        or stat.S_IMODE(info.st_mode) != 0o600
        or info.st_uid != os.geteuid()
    ):
        raise ValueError("Invalid private document")
    return value


class Inspection:
    def __init__(self):
        self.diagnostics = []
        self.view = dict(
            machineAdmission="disabled",
            dispatch=False,
            ownership=dict(center="unverified", skills="absent"),
            operations=[],
            drift=[],
            checks=[],
        )

    def issue(self, exit_code, code, message):
        self.diagnostics.append(diagnostic(code, message, exit_code))

    def lock(self, root):
        try:
            fcntl.flock(root.fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
            return True
        except BlockingIOError:
            self.issue(5, "status-operation-active", "A setup writer holds the lock.")
            return False

    def drift(self, path, reason):
        self.view["drift"].append(dict(path=path, reason=reason))
        self.issue(1, "status-drift", f"Managed path {json.dumps(path)} {reason}.")

    def operation(self, operation, run_id, state):
        self.view["operations"].append(
            dict(operation=operation, runId=run_id, state=state)
        )
        if state == "publication-pending" and operation == "init":
            self.issue(
                5,
                "init-publication-pending",
                f"Init run {run_id} requires publication recovery.",
            )
        elif state not in ("published", "reversed"):
            self.issue(
                5,
                "status-incomplete-operation",
                f"{operation} run {run_id} requires attention ({state}).",
            )


def validate_intent(intent, root, operation, run_id):
    destination = intent["destination"]
    if (
        intent["version"] != 1
        or intent["operation"] != operation + " apply"
        or intent["runId"] != run_id
        or intent["before"] is not None
        or intent["workspace"]
        != dict(pathSha256=path_binding(root.path), directory=list(identity(root.stat)))
        or (
            destination != ".evidence-scout/factory"
            and not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", destination)
        )
        or (operation == "equip" and destination != "skills")
    ):
        raise ValueError("Invalid intent")
    rows = intent["writes"]
    if not isinstance(rows, list) or not rows or len(rows) > 512:
        raise ValueError("Invalid writes")
    directories = set()
    seen = set()
    for row in rows:
        path = row["path"]
        relative(path)
        action = row["action"]
        mode = row["mode"]
        if (
            path in seen
            or (path != "." and str(PurePosixPath(path).parent) not in directories)
            or action not in ("mkdir", "create")
            or type(mode) is not int
            or not 0 <= mode <= 0o777
            or (action == "create" and not re.fullmatch(SHA, row["sha256"]))
        ):
            raise ValueError("Invalid write row")
        seen.add(path)
        if action == "mkdir":
            directories.add(path)
    if "." not in directories:
        raise ValueError("Missing destination row")
    return rows


def inspect_drift(
    inspection, root, target, ledger, rows, operation, *, maintained=False
):
    receipts = {}
    children = {}
    for row in rows:
        path = row["path"]
        receipt = private_document(ledger, "receipt-" + digest(path))
        inode = receipt["identity"]
        if (
            receipt != dict(write=row, identity=inode, before=None)
            or not isinstance(inode, list)
            or len(inode) != 2
            or any(not isinstance(n, str) or not n.isdecimal() for n in inode)
        ):
            raise ValueError("Invalid receipt")
        receipts[path] = inode
        if path != ".":
            children.setdefault(str(PurePosixPath(path).parent), set()).add(
                PurePosixPath(path).name
            )
    info = root.entry(target)
    if info is None or receipts["."] != _image(info):
        inspection.drift(target, "is missing or has changed identity")
        raise ValueError("Destination identity differs")
    for row in rows:
        path = row["path"]
        if maintained and row["action"] == "create":
            continue
        if operation == "init" and path.startswith(".git/"):
            continue
        label = (
            path
            if operation == "init"
            else (target if path == "." else f"{target}/{path}")
        )
        parts = (target,) + relative(path)
        try:
            with Boundaries() as stack:
                parent = stack.descend(root, parts[:-1])
                info = parent.entry(parts[-1])
                if info is None:
                    raise FileNotFoundError(path)
                if row["action"] == "mkdir":
                    directory = stack.directory(parent, parts[-1])
                    if (
                        operation == "equip"
                        and not maintained
                        and (set(directory.list_names()) - children.get(path, set()))
                    ):
                        inspection.drift(label, "contains unmanaged paths")
                else:
                    raw, info = parent.read(parts[-1], LIMIT, single_link=True)
                    if digest(raw) != row["sha256"]:
                        inspection.drift(label, "has changed bytes")
                if stat.S_IMODE(info.st_mode) != row["mode"]:
                    inspection.drift(label, "has changed mode")
                if _image(info) != receipts[path]:
                    inspection.drift(label, "has changed identity")
        except ERRORS:
            inspection.drift(label, "is missing or cannot be read safely")


def inspect_journal(inspection, root, target, operation, name, journal_parent):
    run_id = name.removeprefix(f".factory-{operation}-")
    with Boundaries() as stack:
        if operation == "init" and target == ".evidence-scout/factory" and root.entry(name) is None:
            journal_parent = stack.descend(root, (".evidence-scout", "factory"))
        ledger = _private_ledger(stack, journal_parent, name)
        intent = private_document(ledger, "intent.json")
        rows = validate_intent(intent, root, operation, run_id)
        if operation == "init" and target == ".evidence-scout/factory":
            root = stack.directory(root, ".evidence-scout")
        if intent["destination"] != target:
            pointer = ".factory-publication-" + digest(target)
            if root.entry(pointer) is not None and (
                private_document(root, pointer).get("journal") == name
            ):
                raise ValueError("Claim references a different destination")
            return False
        claim = dict(journal=name, identity=_image(ledger.stat))
        pointer = ".factory-publication-" + digest(target)
        claimed = _matches(root, pointer, claim)
        target = target.split("/")[-1]
        complete = _matches(ledger, "complete.json", intent)
        reversal = dict(intent, operation="equip reverse")
        started = _matches(ledger, "reverse-intent.json", reversal)
        reversed_ = _matches(ledger, "reverse-complete.json", reversal)
        parked = ledger.entry("reversed-skills") is not None
        if started or reversed_ or parked:
            if operation != "equip" or not complete or not claimed or not started:
                raise ValueError("Invalid reversal")
            if reversed_:
                if not parked or root.entry(target) is not None:
                    raise ValueError("Unknown reversal state")
                _verify_tree(stack, ledger, "reversed-skills", ledger, rows)
                inspection.operation(operation, run_id, "reversed")
            else:
                inspection.operation(operation, run_id, "reversal-pending")
            return False
        if not complete:
            inspection.operation(operation, run_id, "publication-pending")
            return False
        expected = {"intent.json", "complete.json"} | {
            "receipt-" + digest(row["path"]) for row in rows
        }
        if not claimed or set(ledger.list_names()) != expected:
            raise ValueError("Unresolved publication")
        maintained = False
        if operation == "init":
            center = stack.directory(root, target)
            if any(name.startswith(".factory-update-") for name in center.list_names()):
                from .maintenance import history, live

                maintained = True
                try:
                    owned, _ = history(stack, center)
                    for path, expected in owned.items():
                        if path.startswith(".git/"):
                            continue
                        try:
                            image, _, inode = live(center, path)
                            if (image, inode) != expected:
                                inspection.drift(
                                    path, "has changed from its managed image"
                                )
                        except ERRORS:
                            inspection.drift(
                                path, "is missing or cannot be read safely"
                            )
                    records = []
                    for name in center.list_names():
                        if name.startswith(".factory-update-"):
                            journal = stack.directory(center, name)
                            records.append(private_document(journal, "intent.json"))
                    reversed_runs = {
                        record["plan"]["target"]
                        for record in records
                        if record["approval"]["operation"] == "rollback apply"
                    }
                    for record in sorted(
                        records, key=lambda row: row["plan"]["sequence"]
                    ):
                        operation_name = record["approval"]["operation"].split()[0]
                        state = "published"
                        if operation_name == "rollback":
                            state = "restored"
                        elif record["runId"] in reversed_runs:
                            state = "reversed"
                        inspection.operation(operation_name, record["runId"], state)
                except ERRORS:
                    inspection.issue(
                        5,
                        "update-recovery-required",
                        "Maintenance history requires reconciliation.",
                    )
        if operation == "equip" and any(
            name.startswith(".factory-update-") for name in root.list_names()
        ):
            from .maintenance import equip_ownership, history, live

            owned, _ = history(stack, root)
            maintained = any(
                private_document(stack.directory(root, name), "intent.json")[
                    "approval"
                ]["operation"]
                == "remove apply"
                for name in root.list_names()
                if name.startswith(".factory-update-")
            )
            if maintained:
                for path in equip_ownership(stack, root).keys() - owned.keys():
                    if live(root, path)[0] is not None:
                        inspection.drift(
                            path, "occupies a previously removed managed path"
                        )
        inspect_drift(
            inspection, root, target, ledger, rows, operation, maintained=maintained
        )
        inspection.operation(operation, run_id, "published")
        inspection.view["ownership"]["center" if operation == "init" else "skills"] = (
            "journaled"
        )
        return True


def inspect_ownership(inspection, root, target, operation):
    names = root.list_names(16384 if operation == "init" else 512)
    journals = set(names)
    if operation == "init" and target == ".evidence-scout/factory":
        with Boundaries() as stack:
            parent = stack.directory(root, ".evidence-scout")
            if parent.entry("factory") is not None:
                journals.update(stack.directory(parent, "factory").list_names())
    prefix = f".factory-{operation}-"
    known = set()
    owned = False
    for name in sorted(journals):
        if not name.startswith(prefix):
            continue
        try:
            if not re.fullmatch(SHA, name.removeprefix(prefix)):
                raise ValueError("Invalid run name")
            known.add(name)
            owned |= inspect_journal(inspection, root, target, operation, name, root)
        except ERRORS:
            inspection.view["operations"].append(
                dict(
                    operation=operation,
                    runId=name.removeprefix(prefix),
                    state="conflicted",
                )
            )
            inspection.issue(
                5,
                "status-invalid-journal",
                f"Run {name} has an unreadable or conflicting journal.",
            )
    pointer = ".factory-publication-" + digest(target)
    with Boundaries() as stack:
        if target == ".evidence-scout/factory":
            root = stack.directory(root, ".evidence-scout")
        if root.entry(pointer) is None:
            return owned
        try:
            if private_document(root, pointer)["journal"] not in known:
                raise ValueError("Missing journal")
        except ERRORS:
            inspection.issue(5, "status-invalid-journal", "Unknown publication claim.")
    return owned


def inspect_verification(inspection, parent, center):
    name = ".factory-freeze-" + digest(str(center.path))
    if parent.entry(name) is None:
        return
    try:
        with Boundaries() as stack:
            state = _private_ledger(stack, parent, name)
            if state.entry("writer") is not None:
                inspection.issue(
                    5, "status-operation-active", "A verification writer lease exists."
                )
                return
            for name in state.list_names():
                if not name.startswith("verify-"):
                    continue
                match = re.fullmatch(f"verify-({UUID})-({UUID})", name)
                if match is None:
                    raise ValueError("Unknown verification attempt")
                freeze_id, run_id = match.groups()
                attempt = stack.directory(state, name)
                if attempt.entry("evidence.json") is None:
                    inspection.view["operations"].append(
                        dict(operation="verify", runId=run_id, state="unfinished")
                    )
                    inspection.issue(
                        5,
                        "verify-recovery-required",
                        f"Verification attempt {run_id} is unfinished.",
                    )
                else:
                    evidence = document(attempt, "evidence.json")
                    body = parse_json(evidence["body"])
                    original = document(attempt, "attempt.json")
                    if (
                        digest(evidence["body"]) != evidence["contentSha256"]
                        or not evidence["signature"]
                        or body["freezeAttemptId"] != freeze_id
                        or body["attemptId"] != run_id
                        or original["attemptId"] != run_id
                        or body["workspace"] != str(center.path)
                        or any(
                            body[key] != original[key]
                            for key in (
                                "workspace",
                                "approvalSha256",
                                "task",
                                "version",
                            )
                        )
                    ):
                        raise ValueError("Unrecognized verification evidence")
    except ERRORS:
        inspection.issue(
            5,
            "status-invalid-verify-state",
            "Private verification state cannot be inspected safely.",
        )


def inspect_inputs(inspection, center, doctor):
    for path in CORE:
        try:
            read_local(center, path)
        except ERRORS:
            inspection.issue(
                3,
                "missing-scaffold-input" if doctor else "missing-status-prerequisite",
                f"Provide readable {path}.",
            )
    try:
        workspace = document(center, "workspace.json")
        ownership = document(center, "ownership.json")
        workspace_id = workspace["workspaceId"]
        if (
            not logical(workspace_id)
            or ownership.get("workspaceId") != workspace_id
            or ownership.get("files") != "create-only"
            or workspace.get("version") != 1
            or ownership.get("version") != 1
        ):
            inspection.issue(
                2,
                "status-ownership-conflict",
                "Workspace and ownership records disagree.",
            )
        elif not doctor:
            inspection.view["workspaceId"] = workspace_id
    except FileNotFoundError:
        pass
    except ERRORS:
        inspection.issue(2, "invalid-status-ownership", "Invalid ownership metadata.")
    try:
        policy = document(center, "governance/gates.json")
        checks = {}
        if not isinstance(policy["checks"], list):
            raise ValueError("Invalid definitions")
        for row in policy["checks"]:
            name, state = row["id"], row["status"]
            if (
                not re.fullmatch(r"[a-z0-9_-]{1,64}/[a-z0-9_-]{1,64}", name)
                or name in checks
                or state not in ("draft", "blocked", "unqualified")
            ):
                raise ValueError("Invalid definition")
            checks[name] = state
        coverage = policy["requiredCoverage"]
        if not isinstance(coverage, list) or any(
            not isinstance(row["status"], str) for row in coverage
        ):
            raise ValueError("Invalid coverage")
        if not doctor and (
            any(row["status"] in ("missing", "unqualified") for row in coverage)
            or any(state in ("draft", "blocked") for state in checks.values())
        ):
            inspection.issue(
                3,
                "status-checks-unqualified",
                "Review draft checks and unresolved required coverage.",
            )
        results = {}
        try:
            reported = document(center, "evidence/check-results.json")["results"]
            if not isinstance(reported, list):
                raise ValueError("Invalid results")
            for row in reported:
                name = row["id"]
                if (
                    name not in checks
                    or name in results
                    or row["outcome"]
                    not in (
                        "pass",
                        "fail",
                        "error",
                        "timeout",
                        "unsupported",
                        "skipped",
                        "inconclusive",
                    )
                ):
                    raise ValueError("Invalid result")
                results[name] = row["outcome"]
        except FileNotFoundError:
            pass
        except ERRORS:
            inspection.issue(2, "invalid-status-results", "Invalid check results.")
            results = {}
        if not doctor:
            inspection.view["checks"] = [
                dict(
                    id=name,
                    definition=state,
                    result=results.get(name),
                    provenance="self-reported",
                )
                for name, state in sorted(checks.items())
            ]
    except FileNotFoundError:
        pass
    except ERRORS:
        inspection.issue(2, "invalid-status-gates", "Invalid local gate definitions.")


def inspect_status(workspace, *, doctor=False):
    inspection = Inspection()
    try:
        with Boundaries() as stack:
            path = Path(os.path.abspath(workspace))
            parent = stack.open_workspace(path.parent, depth_limit=True)
            if not inspection.lock(parent):
                return inspection.diagnostics, inspection.view
            if path.name == "factory" and parent.path.name == ".evidence-scout":
                owned = inspect_ownership(
                    inspection, parent.parent, ".evidence-scout/factory", "init"
                )
            else:
                owned = inspect_ownership(inspection, parent, path.name, "init")
            if any(row["exitCode"] == 5 for row in inspection.diagnostics):
                return inspection.diagnostics, inspection.view
            if parent.entry(path.name) is None:
                inspection.issue(
                    3,
                    "missing-workspace" if doctor else "missing-status-center",
                    "Selected center is absent.",
                )
                return inspection.diagnostics, inspection.view
            center = stack.directory(parent, path.name)
            if not inspection.lock(center):
                return inspection.diagnostics, inspection.view
            inspect_verification(inspection, parent, center)
            if not doctor and not owned:
                inspection.issue(
                    3,
                    "missing-status-ownership",
                    "No completed init matches this Command Center.",
                )
            inspect_inputs(inspection, center, doctor)
            equipped = inspect_ownership(inspection, center, "skills", "equip")
            if not doctor and not equipped:
                if center.entry("skills") is not None:
                    inspection.view["ownership"]["skills"] = "unverified"
                inspection.issue(
                    3,
                    "missing-status-equip",
                    "No fixture equip publication matches skills.",
                )
            if not any(row["exitCode"] == 5 for row in inspection.diagnostics):
                assets = verify_assets()
                if doctor:
                    try:
                        factory = document(center, "factory.yaml")
                        worker = read_local(
                            center, "workers/foreman/worker.md"
                        ).decode()
                        validate_ofs(
                            factory,
                            parse_json(worker.split("---", 2)[1]),
                            indexed(document(center, "workspace.json"), "workspace"),
                        )
                    except FileNotFoundError:
                        inspection.issue(
                            3,
                            "missing-scaffold-input",
                            "Provide the required scaffold documents.",
                        )
                    except ERRORS + (IndexError,):
                        inspection.issue(
                            4,
                            "invalid-scaffold-input",
                            "The local scaffold documents are invalid.",
                        )
                else:
                    render(
                        center,
                        stack,
                        "site-ts",
                        assets,
                        inspection.diagnostics,
                        publication=equipped,
                    )
    except AssetError as error:
        inspection.issue(2, "invalid-validator-pin", str(error))
    except ScopeError as error:
        inspection.diagnostics.append(error.diagnostic)
    except ERRORS:
        inspection.issue(
            3,
            "status-inspection-error",
            "Local status could not complete within inspection limits.",
        )
    return inspection.diagnostics, inspection.view
