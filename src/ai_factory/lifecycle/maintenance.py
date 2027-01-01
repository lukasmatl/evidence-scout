"""Approved managed design updates, with durable before and after images."""

import fcntl
import hmac
import os
import re
import stat
from pathlib import Path

from ..initialization.init_plan import validate_ofs
from ..planning.design import document, indexed, reference, resolve
from ..utils.diagnostics import command_result, diagnostic
from ..utils.scope import (
    Boundaries,
    ScopeError,
    digest,
    identity,
    path_binding,
    relative,
)
from ..utils.serialization import encode, parse_json
from .inspection import Inspection, inspect_inputs, private_document, validate_intent
from .setup_transaction import (
    LIMIT,
    _image,
    _matches,
    _mkdir,
    _private_ledger,
    _record,
    check_expiry,
    reject,
)

HELD = dict(admission="held", execution="disabled")
PREFIX = ".factory-update-"


def binding(center):
    return dict(
        pathSha256=path_binding(center.path), directory=list(identity(center.stat))
    )


def live(center, path):
    with Boundaries() as stack:
        parts = relative(path)
        parent = center
        for part in parts[:-1]:
            if parent.entry(part) is None:
                return None, None, None
            parent = stack.directory(parent, part)
        if parent.entry(parts[-1]) is None:
            return None, None, None
        raw, info = parent.read(parts[-1], LIMIT, single_link=True)
        return (
            dict(type="file", mode=stat.S_IMODE(info.st_mode), sha256=digest(raw)),
            raw,
            _image(info),
        )


def history(stack, center, pending=()):
    parent = center.parent
    destination = center.path.name
    ledger_root = parent
    if destination == "factory" and parent.path.name == ".evidence-scout":
        destination = ".evidence-scout/factory"
        ledger_root = parent.parent

    claim = private_document(parent, ".factory-publication-" + digest(destination))
    name = claim["journal"]
    if not re.fullmatch(r"\.factory-init-[a-f0-9]{64}", name):
        reject("missing-update-ownership", "Provide a journaled Command Center.", 3)
    ledger = _private_ledger(stack, ledger_root, name)
    intent = private_document(ledger, "intent.json")
    rows = validate_intent(
        intent, ledger_root, "init", name.removeprefix(".factory-init-")
    )
    if (
        intent["destination"] != destination
        or claim["identity"] != _image(ledger.stat)
        or not _matches(ledger, "complete.json", intent)
    ):
        reject("missing-update-ownership", "Provide a journaled Command Center.", 3)
    owned = {}
    for row in rows:
        receipt = private_document(ledger, "receipt-" + digest(row["path"]))
        if receipt["write"] != row or receipt["before"] is not None:
            reject("invalid-update-journal", "Invalid init receipt.")
        if row["path"] == "." and receipt["identity"] != _image(center.stat):
            reject("missing-update-ownership", "Center identity changed.", 3)
        if row["action"] == "create":
            owned[row["path"]] = (
                dict(type="file", mode=row["mode"], sha256=row["sha256"]),
                receipt["identity"],
            )
    equipped = equip_ownership(stack, center)
    owned.update(equipped)
    runs = []
    for name in center.list_names():
        if not name.startswith(PREFIX) or name.removeprefix(PREFIX) in pending:
            continue
        journal = _private_ledger(stack, center, name)
        record = private_document(journal, "intent.json")
        run_id = name.removeprefix(PREFIX)
        if (
            not re.fullmatch(r"[a-f0-9]{64}", run_id)
            or journal.entry("preview.json") is None
        ):
            reject(
                "invalid-update-journal", "Maintenance run lacks its approved preview."
            )
        raw, _ = journal.read("preview.json", LIMIT, single_link=True)
        if digest(raw) != run_id or parse_json(raw.decode())["plan"] != record["plan"]:
            reject("invalid-update-journal", "Approved preview differs.")
        if record["runId"] != run_id or record["plan"]["workspace"] != binding(center):
            reject(
                "update-recovery-required",
                f"Maintenance run {run_id} requires reconciliation.",
            )
        runs.append((record["plan"]["sequence"], record, journal))
    reversals = {
        record["plan"]["target"]: record
        for _, record, journal in runs
        if record["approval"]["operation"] == "rollback apply"
        and _matches(journal, "complete.json", record)
    }
    prior = {}
    for sequence, (_, record, journal) in enumerate(
        sorted(runs, key=lambda row: row[0]), 1
    ):
        if record["plan"]["sequence"] != sequence:
            reject("invalid-update-journal", "Invalid maintenance sequence.")
        complete = _matches(journal, "complete.json", record)
        reversal_record = reversals.get(record["runId"])
        if not complete and (
            reversal_record is None or reversal_record["plan"]["history"]["complete"]
        ):
            reject(
                "update-recovery-required",
                f"Maintenance run {record['runId']} requires reconciliation.",
            )
        operation = record["approval"]["operation"]
        if operation == "rollback apply":
            target = record["plan"]["target"]
            original = prior.get(target)
            if (
                original is None
                or original["sequence"] != sequence - 1
                or record["approval"]["target"] != target
                or record["plan"]["changes"]
                != [
                    dict(path=row["path"], before=row["after"], after=row["before"])
                    for row in original["changes"]
                ]
            ):
                reject("invalid-update-journal", "Rollback history differs.")
        elif operation not in ("update apply", "remove apply"):
            reject("invalid-update-journal", "Unknown maintenance operation.")
        published = []
        prior[record["runId"]] = dict(record["plan"], changes=published)
        for index, row in enumerate(record["plan"]["changes"]):
            path = row["path"]
            relative(path)
            if operation == "remove apply" and (
                path not in equipped
                or row["after"] is not None
                or not re.fullmatch(
                    r"skills/assets/skills/[^/]+/"
                    + re.escape(record["plan"]["target"])
                    + r"/.+",
                    path,
                )
            ):
                reject("invalid-update-journal", "Removal history differs.")
            if (
                path not in equipped
                and path not in ("design.json", "governance/gates.json")
                and not re.match(r"repositories/[a-z0-9_-]+/", path)
            ):
                reject(
                    "invalid-update-journal", "Maintenance path outside managed scope."
                )
            if owned.get(path, (None, None))[0] != row["before"]:
                reject("invalid-update-journal", "Maintenance history differs.")
            if row["before"]:
                raw, _ = journal.read(f"before-{index}", LIMIT, single_link=True)
                if digest(raw) != row["before"]["sha256"]:
                    reject("invalid-update-journal", "Maintenance backup differs.")
            if row["after"] and journal.entry(f"candidate-{index}") is not None:
                raw, _ = journal.read(f"candidate-{index}", LIMIT, single_link=True)
                if digest(raw) != row["after"]["sha256"]:
                    reject("invalid-update-journal", "Maintenance candidate differs.")
            prepared = private_document(journal, f"prepared-{index}")
            if prepared["before"] != owned.get(path, (None, None))[1]:
                reject("invalid-update-journal", "Maintenance before identity differs.")
            if not complete and journal.entry(f"receipt-{index}") is None:
                if journal.entry(f"original-{index}") is not None:
                    reject("invalid-update-journal", "Unresolved original image.")
                if row["after"]:
                    raw, info = journal.read(f"after-{index}", LIMIT, single_link=True)
                    if (
                        digest(raw) != row["after"]["sha256"]
                        or stat.S_IMODE(info.st_mode) != row["after"]["mode"]
                        or _image(info) != prepared["after"]
                    ):
                        reject("invalid-update-journal", "Unresolved staged image.")
                continue
            receipt = private_document(journal, f"receipt-{index}")
            published.append(row)
            if row["before"]:
                raw, info = journal.read(f"original-{index}", LIMIT, single_link=True)
                if (
                    digest(raw) != row["before"]["sha256"]
                    or stat.S_IMODE(info.st_mode) != row["before"]["mode"]
                    or _image(info) != prepared["before"]
                ):
                    reject("invalid-update-journal", "Original image differs.")
            if receipt["identity"] != prepared["after"]:
                reject("invalid-update-journal", "Maintenance after identity differs.")
            if row["after"]:
                owned[path] = (row["after"], receipt["identity"])
            else:
                owned.pop(path, None)
    return owned, len(runs)


def candidate(stack, center, bundle_path, diagnostics):
    owned, sequence = history(stack, center)
    bundle, bundle_hash = document("update bundle", bundle_path)
    if (
        set(bundle) != {"version", "assessment", "mapping", "selection"}
        or bundle["version"] != 1
    ):
        reject(
            "invalid-update-bundle",
            "Supply the local assessment, mapping and selection documents.",
            2,
        )
    for path in ("workspace.json", "design.json", "governance/gates.json"):
        before, _, inode = live(center, path)
        if owned.get(path) != (before, inode):
            reject("update-path-conflict", f"Restore or review managed path {path}.", 2)
    inspection = Inspection()
    inspect_inputs(inspection, center, True)
    if inspection.diagnostics:
        reject("update-scaffold-invalid", "Offline scaffold validation failed.", 3)
    validate_ofs(
        parse_json(live(center, "factory.yaml")[1].decode()),
        parse_json(
            live(center, "workers/foreman/worker.md")[1].decode().split("---", 2)[1]
        ),
        indexed(parse_json(live(center, "workspace.json")[1].decode()), "workspace"),
    )
    mapping = parse_json(live(center, "workspace.json")[1].decode())
    requested, _ = document("update mapping", bundle["mapping"])
    if requested["workspaceId"] != mapping["workspaceId"] or indexed(
        requested, "mapping"
    ) != indexed(mapping, "workspace"):
        reject("update-mapping-conflict", "Use the published repository mappings.", 2)
    previous = parse_json(live(center, "design.json")[1].decode())["design"]
    before_gates = previous["deliveryGates"]
    if encode(before_gates) != live(center, "governance/gates.json")[1]:
        reject("update-path-conflict", "Saved gates differ.", 2)
    _, selection_hash = document("update selection", bundle["selection"])
    result = resolve(
        dict(
            bundle,
            workspace=str(center.parent.path),
            saved=str(center.path / "design.json"),
        ),
        diagnostics,
        recheck=True,
    )
    if not result:
        return None, {}
    design = result["design"]
    for row in design["selection"]["repositories"]:
        texts = list(row["defer"].values())
        texts.extend(
            v for book in row.get("runbooks", {}).values() for v in book.values()
        )
        if any(
            isinstance(v, str)
            and re.search(r"""(?:^|[\s"'(<=>`])(?:/|[A-Za-z]:[\\/]|\\\\)""", v)
            for v in texts
        ):
            reject(
                "private-design-text",
                "Use shareable revisit conditions and runbook instructions.",
                2,
            )
    after_gates = design["deliveryGates"]
    before_checks = {row["id"]: row for row in before_gates["checks"]}
    after_checks = {row["id"]: row for row in after_gates["checks"]}
    required = {
        key for row in before_gates["requiredCoverage"] for key in row["checkIds"]
    }
    after_required = {
        key for row in after_gates["requiredCoverage"] for key in row["checkIds"]
    }
    coverage = [
        dict(
            id=key,
            before=before_checks.get(key),
            after=after_checks.get(key),
            required=key in required,
        )
        for key in sorted(before_checks.keys() | after_checks.keys())
        if before_checks.get(key) != after_checks.get(key)
    ]
    for key in sorted(required - (after_required & after_checks.keys())):
        diagnostics.append(
            diagnostic(
                "update-required-coverage-lost",
                f"Required check {key} would lose coverage.",
                4,
            )
        )
    delta = design.pop("proposalDelta")
    unchanged = design["unchangedReferences"]
    inputs = dict(design["inputs"])
    design["inputs"] = dict(inputs, saved=None)
    design["unchangedReferences"] = []
    rendered = {row["path"]: row["content"].encode() for row in design["fileDiff"]}
    rendered["design.json"] = encode(
        dict(command_result("design plan", "plan", []), design=design)
    )
    rendered["governance/gates.json"] = encode(after_gates)
    changes, directories = [], set()
    previous_paths = {row["path"] for row in previous["fileDiff"]}
    for path in sorted(rendered.keys() | previous_paths):
        if path not in ("design.json", "governance/gates.json") and not re.match(
            r"repositories/[a-z0-9_-]+/", path
        ):
            reject("update-path-conflict", "Path outside managed update scope.", 2)
        before, _, inode = live(center, path)
        if owned.get(path, (None, None)) != (before, inode) or (
            path in previous_paths and path not in owned
        ):
            reject(
                "update-path-conflict",
                f"Managed path {path} differs from its published baseline.",
                2,
            )
        content = rendered.get(path)
        after = (
            None
            if content is None
            else dict(
                type="file",
                mode=before["mode"] if before else 0o644,
                sha256=digest(content),
            )
        )
        if before != after:
            changes.append(dict(path=path, before=before, after=after))
            if after:
                parts = relative(path)
                parent = center
                for index, part in enumerate(parts[:-1]):
                    if parent is None or parent.entry(part) is None:
                        directories.add("/".join(parts[: index + 1]))
                        parent = None
                    else:
                        parent = stack.directory(parent, part)
    return dict(
        version=1,
        workspace=binding(center),
        sequence=sequence + 1,
        bundleSha256=bundle_hash,
        selectionSha256=selection_hash,
        inputs=inputs,
        coverage=coverage,
        requiredCoverage=dict(
            before=before_gates["requiredCoverage"],
            after=after_gates["requiredCoverage"],
        ),
        designDelta=delta,
        unchangedReferences=unchanged,
        directories=sorted(directories),
        changes=changes,
        execution="disabled",
    ), rendered


def authorize(values, operation="update", target=None):
    scope_code = (
        "remove-approval-scope" if operation == "remove" else "update-approval-scope"
    )
    key = os.environ.get(f"FACTORY_FIXTURE_{operation.upper()}_KEY", "")
    if not re.fullmatch(r"[a-f0-9]{64}", key):
        reject("operation-gated", f"Configure the fixture {operation} issuer.", 3)
    approval, _ = document("update approval", values["approval"])
    signature = approval.pop("signature", "")
    if not isinstance(signature, str) or not hmac.compare_digest(
        signature, hmac.digest(bytes.fromhex(key), encode(approval), "sha256").hex()
    ):
        reject(
            f"untrusted-{operation}-approval"
            if operation == "remove"
            else "untrusted-update-approval",
            "Use a sealed fixture approval.",
            2,
        )
    if (
        set(approval)
        != {
            "version",
            "issuer",
            "operation",
            "planSha256",
            "expiresAt",
            "bundle" if operation == "update" else "target",
        }
        or approval["version"] != 1
        or approval["issuer"] != "fixture-owner"
        or approval["operation"] != f"{operation} apply"
        or (operation != "update" and approval.get("target") != target)
        or not re.fullmatch(r"[a-f0-9]{64}", approval["planSha256"])
    ):
        reject(scope_code, "Approval scope differs.", 2)
    check_expiry(approval)
    if values.get("resume"):
        if values["resume"] != approval["planSha256"]:
            reject(scope_code, "Resume scope differs.", 2)
        return approval, None, None
    envelope, raw_hash = document("update plan", values["apply"])
    path = Path(values["apply"]).absolute()
    with Boundaries() as stack:
        raw, _ = stack.open_workspace(path.parent).read(
            path.name, LIMIT, single_link=True
        )
    if digest(raw) != raw_hash:
        reject(scope_code, "Approved preview changed.", 2)
    if (
        raw_hash != approval["planSha256"]
        or envelope["command"] != operation
        or envelope["phase"] != "plan"
        or envelope["exitCode"] != 0
        or envelope["schemaVersion"] != 1
    ):
        reject(scope_code, "Approved preview differs.", 2)
    return approval, envelope["plan"], raw


def apply(stack, center, plan, rendered, approval, preview_bytes, report):
    run_id = approval["planSha256"]
    report["update"]["runId"] = run_id
    owned, _ = operation_base(stack, center, plan, approval, run_id)
    record = dict(runId=run_id, plan=plan, approval=approval)
    journal = _mkdir(stack, center, PREFIX + run_id, 0o700)
    _record(journal, "intent.json", record)
    journal.write_new("preview.json", preview_bytes, 0o600, fixed_mode=True)
    os.fsync(journal.fd)
    for index, row in enumerate(plan["changes"]):
        before, raw, inode = live(center, row["path"])
        if (before, inode) != owned.get(row["path"], (None, None)) or before != row[
            "before"
        ]:
            reject("update-path-conflict", "Managed file changed before staging.")
        if before:
            journal.write_new(f"before-{index}", raw, 0o600, fixed_mode=True)
        staged = None
        if row["after"]:
            journal.write_new(
                f"after-{index}",
                rendered[row["path"]],
                row["after"]["mode"],
                fixed_mode=True,
            )
            staged = _image(journal.entry(f"after-{index}"))
            journal.write_new(
                f"candidate-{index}", rendered[row["path"]], 0o600, fixed_mode=True
            )
        _record(journal, f"prepared-{index}", dict(before=inode, after=staged))
    os.fsync(journal.fd)
    if os.environ.get("FACTORY_FIXTURE_UPDATE_INTERRUPT") == "after-journal":
        reject("update-recovery-required", "Maintenance run requires reconciliation.")
    publish(stack, center, journal, record, report)


def state(stack, center, journal, index, row, owned):
    prepared = private_document(journal, f"prepared-{index}")
    before, after = row["before"], row["after"]
    if (before, prepared["before"]) != owned.get(row["path"], (None, None)):
        reject("invalid-update-journal", "Prepared ownership differs.")
    if before:
        raw, _ = journal.read(f"before-{index}", LIMIT, single_link=True)
        if digest(raw) != before["sha256"]:
            reject("invalid-update-journal", "Backup differs.")
    if after and journal.entry(f"candidate-{index}") is not None:
        raw, _ = journal.read(f"candidate-{index}", LIMIT, single_link=True)
        if digest(raw) != after["sha256"]:
            reject("invalid-update-journal", "Candidate image differs.")
    original = journal.entry(f"original-{index}")
    stage = journal.entry(f"after-{index}")
    for name, entry, expected, inode in (
        (f"original-{index}", original, before, prepared["before"]),
        (f"after-{index}", stage, after, prepared["after"]),
    ):
        if entry is not None:
            raw, info = journal.read(name, LIMIT, single_link=True)
            if (
                not expected
                or digest(raw) != expected["sha256"]
                or stat.S_IMODE(info.st_mode) != expected["mode"]
                or _image(info) != inode
            ):
                reject("update-recovery-required", "Retained image differs.")
    actual, _, inode = live(center, row["path"])
    if (
        (actual, inode) == (after, prepared["after"])
        and (not before or original is not None)
        and stage is None
    ):
        result = "published"
    elif (
        (actual, inode) == (before, prepared["before"])
        and original is None
        and (not after or stage is not None)
    ):
        result = "ready"
    elif actual is None and original is not None and after and stage is not None:
        result = "ready"
    else:
        reject("update-recovery-required", "Managed path requires inspection.")
    if journal.entry(f"receipt-{index}") is not None:
        if result != "published" or not _matches(
            journal, f"receipt-{index}", dict(identity=prepared["after"])
        ):
            reject("update-recovery-required", "Completed mutation has drifted.")
        result = "complete"
    return result, prepared


def publish(stack, center, journal, record, report):
    plan, approval = record["plan"], record["approval"]
    owned, sequence = operation_base(stack, center, plan, approval, record["runId"])
    if plan["sequence"] != sequence + 1:
        reject(
            "update-recovery-required", "Run is not the latest maintenance operation."
        )
    for index, row in enumerate(plan["changes"]):
        state(stack, center, journal, index, row, owned)
    if approval["operation"] == "remove apply":
        validate_removal(stack, center, owned, plan["target"], plan["changes"])
    for index, path in enumerate(plan["directories"]):
        parts = relative(path)
        parent = stack.descend(center, parts[:-1])
        entry = parent.entry(parts[-1])
        receipt = f"directory-{index}"
        if entry is None and journal.entry(receipt) is None:
            directory = _mkdir(stack, parent, parts[-1], 0o755)
            _record(journal, receipt, dict(identity=_image(directory.stat)))
            report["writeSet"].append(dict(path=path, action="mkdir", mode=0o755))
        elif (
            entry is None
            or not stat.S_ISDIR(entry.st_mode)
            or not _matches(journal, receipt, dict(identity=_image(entry)))
        ):
            reject("update-recovery-required", "Directory ownership is ambiguous.")
    for index, row in enumerate(plan["changes"]):
        check_expiry(approval)
        status, prepared = state(stack, center, journal, index, row, owned)
        if status == "complete":
            continue
        path, before, after = row["path"], row["before"], row["after"]
        parts = relative(path)
        parent = stack.descend(center, parts[:-1])
        name = parts[-1]
        parent.check()
        journal.check()
        if status == "ready":
            if before and journal.entry(f"original-{index}") is None:
                os.rename(
                    name,
                    f"original-{index}",
                    src_dir_fd=parent.fd,
                    dst_dir_fd=journal.fd,
                )
                os.fsync(parent.fd)
                os.fsync(journal.fd)
                state(stack, center, journal, index, row, owned)
            if after:
                os.link(
                    f"after-{index}",
                    name,
                    src_dir_fd=journal.fd,
                    dst_dir_fd=parent.fd,
                    follow_symlinks=False,
                )
                os.fsync(parent.fd)
                os.unlink(f"after-{index}", dir_fd=journal.fd)
                os.fsync(journal.fd)
            report["writeSet"].append(
                dict(
                    path=path,
                    action="replace"
                    if before and after
                    else "create"
                    if after
                    else "delete",
                    **(
                        {key: after[key] for key in ("sha256", "mode")} if after else {}
                    ),
                )
            )
        parent.check()
        journal.check()
        actual, _, inode = live(center, path)
        if (actual, inode) != (after, prepared["after"]):
            reject("update-revalidation-failed", "Published image differs.")
        _record(journal, f"receipt-{index}", dict(identity=inode))
        if os.environ.get("FACTORY_FIXTURE_UPDATE_INTERRUPT") == "between-writes" or (
            approval["operation"] == "remove apply"
            and os.environ.get("FACTORY_FIXTURE_REMOVE_INTERRUPT") == "after-write"
        ):
            reject(
                "update-recovery-required", "Maintenance run requires reconciliation."
            )
    for index, row in enumerate(plan["changes"]):
        state(stack, center, journal, index, row, owned)
    if approval["operation"] == "update apply":
        revalidate(center, plan, approval)
    elif approval["operation"] == "remove apply":
        validate_removal(stack, center, owned, plan["target"], plan["changes"])
    check_expiry(approval)
    _record(journal, "complete.json", record)
    report["update"]["outcome"] = (
        "restored" if approval["operation"] == "rollback apply" else "applied"
    )


def revalidate(center, plan, approval):
    bundle, bundle_hash = document("update bundle", approval["bundle"])
    _, selection_hash = document("update selection", bundle["selection"])
    problems = []
    resolved = resolve(
        dict(
            bundle,
            workspace=str(center.parent.path),
            saved=str(center.path / "design.json"),
        ),
        problems,
        recheck=True,
    )
    if (
        bundle_hash != plan["bundleSha256"]
        or selection_hash != plan["selectionSha256"]
        or problems
        or not resolved
        or any(
            resolved["design"]["inputs"][key] != plan["inputs"][key]
            for key in ("assessment", "mapping", "selection", "scope")
        )
    ):
        reject(
            "update-revalidation-failed",
            "Reassessment inputs changed before completion.",
        )


def original_run(stack, center, target):
    if (
        not re.fullmatch(r"[a-f0-9]{64}", target)
        or center.entry(PREFIX + target) is None
    ):
        reject(
            "rollback-not-current",
            "Select the latest maintenance transaction for reversal.",
            2,
        )
    journal = _private_ledger(stack, center, PREFIX + target)
    record = private_document(journal, "intent.json")
    raw, _ = journal.read("preview.json", LIMIT, single_link=True)
    if (
        digest(raw) != target
        or record["runId"] != target
        or parse_json(raw.decode())["plan"] != record["plan"]
        or record["plan"]["workspace"] != binding(center)
        or record["approval"]["operation"] not in ("update apply", "remove apply")
    ):
        reject("invalid-update-journal", "Original update record differs.")
    return journal, record, _matches(journal, "complete.json", record)


def operation_base(stack, center, plan, approval, run_id):
    if approval["operation"] != "rollback apply" or plan["history"]["complete"]:
        return history(stack, center, pending=(run_id,))
    target = plan["target"]
    journal, record, complete = original_run(stack, center, target)
    owned, sequence = history(stack, center, pending=(run_id, target))
    if complete or record["plan"]["sequence"] != sequence + 1:
        reject("rollback-not-current", "Original update no longer matches.", 5)
    changes = {row["path"]: row for row in plan["changes"]}
    for index, row in enumerate(record["plan"]["changes"]):
        path = row["path"]
        if path in changes:
            prepared = private_document(journal, f"prepared-{index}")
            if (
                changes[path]
                != dict(path=path, before=row["after"], after=row["before"])
                or not _matches(
                    journal, f"receipt-{index}", dict(identity=prepared["after"])
                )
                or owned.get(path, (None, None)) != (row["before"], prepared["before"])
            ):
                reject("invalid-update-journal", "Original receipt differs.")
            if row["before"]:
                raw, info = journal.read(f"original-{index}", LIMIT, single_link=True)
                backup, _ = journal.read(f"before-{index}", LIMIT, single_link=True)
                if (
                    raw != backup
                    or digest(raw) != row["before"]["sha256"]
                    or stat.S_IMODE(info.st_mode) != row["before"]["mode"]
                    or _image(info) != prepared["before"]
                ):
                    reject("invalid-update-journal", "Original rollback image differs.")
            if row["after"]:
                owned[path] = (row["after"], prepared["after"])
            else:
                owned.pop(path, None)
        else:
            status, _ = state(stack, center, journal, index, row, owned)
            if status != "ready" or live(center, path)[0] != row["before"]:
                reject("update-recovery-required", "Unresolved original update path.")
    return owned, sequence + 1


def reversal(stack, center, target):
    journal, record, complete = original_run(stack, center, target)
    original = record["plan"]
    owned, sequence = history(stack, center, pending=() if complete else (target,))
    if original["sequence"] != sequence + (not complete):
        reject(
            "rollback-not-current",
            "Select the latest maintenance transaction for reversal.",
            2,
        )
    changes, rendered = [], {}
    for index, row in enumerate(original["changes"]):
        path = row["path"]
        actual, _, inode = live(center, path)
        if not complete:
            status, _ = state(stack, center, journal, index, row, owned)
            if status == "ready" and actual == row["before"]:
                continue
            if status != "complete":
                reject("update-recovery-required", "Unresolved original update path.")
        elif (actual, inode) != owned.get(path, (None, None)) or actual != row["after"]:
            reject("rollback-path-conflict", f"Managed path {path} has changed.", 2)
        changes.append(dict(path=path, before=row["after"], after=row["before"]))
        if row["before"]:
            rendered[path], _ = journal.read(f"before-{index}", LIMIT, single_link=True)
            if digest(rendered[path]) != row["before"]["sha256"]:
                reject("invalid-update-journal", "Backup differs.")
    return dict(
        version=1,
        workspace=binding(center),
        target=target,
        sequence=original["sequence"] + 1,
        changes=changes,
        directories=[],
        coverage=[],
        execution="disabled",
        history=dict(runId=target, complete=complete),
    ), rendered


def update(values, operation="update", target=None):
    diagnostics = []
    report = dict(update=HELD.copy(), writeSet=[])
    try:
        with Boundaries() as stack:
            center = stack.open_workspace(values["workspace"])
            mutating = bool(values.get("apply") or values.get("resume"))
            fcntl.flock(
                center.parent.fd,
                (fcntl.LOCK_EX if mutating else fcntl.LOCK_SH) | fcntl.LOCK_NB,
            )
            fcntl.flock(
                center.fd,
                (fcntl.LOCK_EX if mutating else fcntl.LOCK_SH) | fcntl.LOCK_NB,
            )
            freeze = ".factory-freeze-" + digest(str(center.path))
            if (
                center.parent.entry(freeze) is not None
                and stack.directory(center.parent, freeze).entry("writer") is not None
            ):
                reject(
                    "update-workspace-locked",
                    "A verification writer holds the workspace lease.",
                )
            if mutating:
                approval, approved, preview_bytes = authorize(values, operation, target)
                run_id = approval["planSha256"]
                if center.entry(PREFIX + run_id) is not None:
                    report["update"]["runId"] = run_id
                    journal = _private_ledger(stack, center, PREFIX + run_id)
                    record = private_document(journal, "intent.json")
                    raw, _ = journal.read("preview.json", LIMIT, single_link=True)
                    if (
                        digest(raw) != run_id
                        or record["runId"] != run_id
                        or record["approval"] != approval
                        or record["plan"] != parse_json(raw.decode())["plan"]
                        or record["plan"]["workspace"] != binding(center)
                    ):
                        report["update"].pop("runId")
                        reject(
                            f"{operation}-approval-scope",
                            "Stored authorization differs.",
                            2,
                        )
                    if _matches(journal, "complete.json", record):
                        owned, sequence = history(stack, center)
                        if sequence != record["plan"]["sequence"] or any(
                            (live(center, row["path"])[0], live(center, row["path"])[2])
                            != owned.get(row["path"], (None, None))
                            for row in record["plan"]["changes"]
                        ):
                            reject(
                                "update-recovery-required", "Completed run has drifted."
                            )
                        report["update"]["outcome"] = "unchanged"
                    elif values.get("resume"):
                        if operation == "update":
                            revalidate(center, record["plan"], approval)
                        publish(stack, center, journal, record, report)
                    else:
                        reject(
                            "update-recovery-required",
                            "Resume the existing maintenance run.",
                        )
                    return diagnostics, report
                if values.get("resume"):
                    reject(
                        "unknown-maintenance-run",
                        "Select an existing maintenance run.",
                        3,
                    )
            if operation == "rollback":
                plan, rendered = reversal(stack, center, target)
            elif operation == "remove":
                plan, rendered = removal(stack, center, target)
            else:
                bundle = approval["bundle"] if mutating else values["bundle"]
                plan, rendered = candidate(stack, center, bundle, diagnostics)
            if not mutating:
                if plan is not None:
                    report["plan"] = plan
            elif not any(row["exitCode"] for row in diagnostics):
                if plan != approved:
                    reject(
                        "stale-update-plan", "Obtain approval for a fresh preview.", 3
                    )
                if plan["changes"] or operation == "rollback":
                    apply(
                        stack, center, plan, rendered, approval, preview_bytes, report
                    )
                else:
                    report["update"]["outcome"] = "unchanged"
    except ScopeError as error:
        diagnostics.append(error.diagnostic)
    except BlockingIOError:
        diagnostics.append(
            diagnostic(
                "update-workspace-locked",
                "Another operation holds the workspace lease.",
                5,
            )
        )
    except FileNotFoundError:
        diagnostics.append(
            diagnostic(
                "update-recovery-required"
                if report["update"].get("runId")
                else "missing-update-ownership",
                "Review the retained maintenance journal."
                if report["update"].get("runId")
                else "Provide a journaled Command Center.",
                5 if report["update"].get("runId") else 3,
            )
        )
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        diagnostics.append(
            diagnostic(
                "update-recovery-required"
                if report["update"].get("runId")
                else "invalid-update-input",
                "Review the maintenance inputs and retained journal.",
                5 if report["update"].get("runId") else 2,
            )
        )
    if (
        report["update"].get("runId")
        and diagnostics
        and not any(row["exitCode"] == 5 for row in diagnostics)
    ):
        diagnostics.append(
            diagnostic(
                "update-recovery-required",
                "Maintenance run requires reconciliation.",
                5,
            )
        )
    return diagnostics, report


def equip_ownership(stack, center):
    pointer = ".factory-publication-" + digest("skills")
    if center.entry(pointer) is None:
        return {}
    claim = private_document(center, pointer)
    name = claim["journal"]
    if not re.fullmatch(r"\.factory-equip-[a-f0-9]{64}", name):
        reject("invalid-update-journal", "Invalid equip claim.")
    ledger = _private_ledger(stack, center, name)
    intent = private_document(ledger, "intent.json")
    rows = validate_intent(
        intent, center, "equip", name.removeprefix(".factory-equip-")
    )
    if (
        claim != dict(journal=name, identity=_image(ledger.stat))
        or intent["destination"] != "skills"
        or not _matches(ledger, "complete.json", intent)
    ):
        reject("update-recovery-required", "Equip ownership requires reconciliation.")
    if ledger.entry("reverse-intent.json") is not None:
        if (
            _matches(
                ledger, "reverse-complete.json", dict(intent, operation="equip reverse")
            )
            and center.entry("skills") is None
        ):
            return {}
        reject("update-recovery-required", "Equip reversal requires reconciliation.")
    owned = {}
    for row in rows:
        path = row["path"]
        receipt = private_document(ledger, "receipt-" + digest(path))
        inode = receipt["identity"]
        if receipt != dict(write=row, identity=inode, before=None):
            reject("invalid-update-journal", "Invalid equip receipt.")
        if row["action"] == "mkdir":
            parts = ("skills",) + relative(path)
            directory = stack.descend(center, parts)
            if (
                _image(directory.stat) != inode
                or stat.S_IMODE(directory.stat.st_mode) != row["mode"]
            ):
                reject(
                    "remove-path-conflict",
                    "Installed directory identity or mode changed.",
                    2,
                )
        else:
            owned["skills/" + path] = (
                dict(type="file", mode=row["mode"], sha256=row["sha256"]),
                inode,
            )
    return owned


def validate_removal(stack, center, owned, target, changes):
    for path in ("workspace.json", "design.json", "governance/gates.json"):
        actual, _, inode = live(center, path)
        if (actual, inode) != owned.get(path):
            reject(
                "managed-coverage-drift",
                f"Review managed path {path} before admission.",
                3,
            )
    inspection = Inspection()
    inspect_inputs(inspection, center, True)
    if inspection.diagnostics:
        reject("update-scaffold-invalid", "Offline scaffold validation failed.", 3)
    gates = parse_json(live(center, "governance/gates.json")[1].decode())
    mapping = indexed(
        parse_json(live(center, "workspace.json")[1].decode()), "workspace"
    )
    checks = {row["id"]: row for row in gates["checks"]}
    for key in {key for row in gates["requiredCoverage"] for key in row["checkIds"]}:
        if key not in checks:
            reject(
                "update-required-coverage-lost", f"Required check {key} is absent.", 4
            )
        check = checks[key]
        ref = check.get("reference")
        if ref:
            repo = mapping[check["repository"]]
            repository = stack.descend(center.parent, relative(repo["path"]))
            source = ref["path"]
            if "section" in ref:
                source += "#" + ref["section"]
            if (
                reference(repository, [], source, repo["id"], key)["sha256"]
                != ref["sha256"]
            ):
                reject(
                    "stale-required-check-reference",
                    f"Refresh the reviewed reference for {key}.",
                    3,
                )
    removed = {row["path"] for row in changes}
    if not removed:
        return
    pattern = re.compile(
        rb"(?<![a-zA-Z0-9_-])" + target.encode() + rb"(?![a-zA-Z0-9_-])"
    )
    remaining, budget = 4096, 16 * 1024 * 1024

    def walk(directory, prefix, depth):
        nonlocal remaining, budget
        for name in directory.list_names():
            remaining -= 1
            if remaining < 0 or depth > 16:
                reject(
                    "remove-reference-limit",
                    "Local reference scan exceeded its limit.",
                    3,
                )
            if name == ".git" or (
                not prefix
                and re.fullmatch(
                    r"\.factory-(?:equip|update|publication)-[a-f0-9]{64}", name
                )
            ):
                continue
            path = prefix + name
            if path in removed:
                continue
            info = directory.entry(name)
            if info is not None and stat.S_ISDIR(info.st_mode):
                walk(stack.directory(directory, name), path + "/", depth + 1)
            else:
                if (
                    info is None
                    or not stat.S_ISREG(info.st_mode)
                    or info.st_size > 256 * 1024
                ):
                    reject(
                        "remove-reference-unavailable",
                        "A local reference could not be checked safely.",
                        3,
                    )
                budget -= info.st_size
                if budget < 0:
                    reject(
                        "remove-reference-limit",
                        "Local reference scan exceeded its byte limit.",
                        3,
                    )
                raw, _ = directory.read(name, 256 * 1024, single_link=True)
                if pattern.search(raw):
                    reject("remove-in-use", f"The skill is referenced by {path}.", 2)

    walk(center, "", 0)


def removal(stack, center, target):
    if not isinstance(target, str) or not re.fullmatch(r"[a-z0-9_-]{1,64}", target):
        reject("invalid-remove-target", "Use an installed skill ID.", 2)
    owned, sequence = history(stack, center)
    equipped = equip_ownership(stack, center)
    roots = [
        path.rsplit("/", 1)[0] + "/"
        for path in equipped
        if re.fullmatch(r"skills/assets/skills/[^/]+/" + target + "/SKILL.md", path)
    ]
    if not roots:
        reject("missing-managed-skill", "Provide a journaled installed skill.", 3)
    if len(roots) != 1:
        reject(
            "ambiguous-remove-target",
            "Skill ID matches several managed publications.",
            2,
        )
    changes = []
    for path in sorted(equipped):
        if not path.startswith(roots[0]):
            continue
        actual, _, inode = live(center, path)
        if (actual, inode) != owned.get(path, (None, None)):
            reject("remove-path-conflict", f"Managed skill file {path} has changed.", 2)
        if actual:
            changes.append(dict(path=path, before=actual, after=None))
    validate_removal(stack, center, owned, target, changes)
    return dict(
        version=1,
        workspace=binding(center),
        target=target,
        sequence=sequence + 1,
        changes=changes,
        directories=[],
        coverage=[],
        execution="disabled",
        skillsDirectory=_image(center.entry("skills")),
        history=[
            record["runId"]
            for record in sorted(
                (
                    private_document(stack.directory(center, name), "intent.json")
                    for name in center.list_names()
                    if name.startswith(PREFIX)
                ),
                key=lambda row: row["plan"]["sequence"],
            )
        ],
    ), {}
