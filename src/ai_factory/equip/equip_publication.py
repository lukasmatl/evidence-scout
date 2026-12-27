"""Approved, fixture-only equip installation and recovery."""

import hmac
import os
import re

from ..lifecycle.setup_transaction import check_expiry, publish_setup, reject
from ..planning.design import document
from ..resources.asset_store import AssetError, verify_assets
from ..utils.scope import ScopeError, digest
from ..utils.serialization import encode
from .equip_plan import LICENSE, render
from .equip_reverse import reverse_setup


def equip_publication(values, *, reverse=False):
    diagnostics = []
    report = {}
    key = os.environ.get("FACTORY_FIXTURE_EQUIP_KEY")

    def prepare(root, stack):
        body = {k: v for k, v in approval.items() if k != "signature"}
        signature = approval.get("signature")
        expected = hmac.digest(bytes.fromhex(key), encode(body), "sha256").hex()
        if (
            not isinstance(signature, str)
            or not re.fullmatch(r"[a-f0-9]{64}", signature)
            or not hmac.compare_digest(signature, expected)
            or body.get("issuer") != "fixture-owner"
        ):
            reject("untrusted-equip-approval", "Use a sealed fixture approval.", 2)
        plan = envelope.get("plan")
        if (
            envelope.get("schemaVersion") != 1
            or envelope.get("command") != "equip plan"
            or envelope.get("exitCode") not in (0, 1)
            or not isinstance(plan, dict)
            or plan.get("version") != 1
            or body.get("version") != 1
            or plan.get("sha256")
            != digest(encode({k: v for k, v in plan.items() if k != "sha256"}))
        ):
            reject("invalid-equip-plan", "Use a completed, digest-bound preview.", 2)
        if (
            body.get("operation") != ("equip reverse" if reverse else "equip apply")
            or body.get("planSha256") != plan["sha256"]
            or any(
                encode(body.get(k)) != encode(plan.get(k))
                for k in ("workspace", "workspaceId")
            )
        ):
            reject("equip-approval-scope", "Approval scope differs.", 2)
        approved_rows = plan["proposedWrites"]
        if reverse:
            approved_rows = [dict(row, action="delete") for row in approved_rows]
        if encode(body.get("writeSet")) != encode(approved_rows):
            reject("equip-approval-write-set", "Approval write set differs.", 2)
        check_expiry(body)
        if "selection" in plan:
            from .selected_plan import preview

            if reverse:
                reject("invalid-equip-plan", "Selection reversal unavailable.", 2)
            current, contents = preview(root, stack, verify_assets())
            if encode(current) != encode(plan):
                reject("stale-equip-plan", "Refresh the reviewed equip plan.", 3)
            return dict(
                plan,
                destination=".agents",
                writeSet=plan["directories"]
                + [
                    dict(row, path=row["path"].removeprefix(".agents/"))
                    for row in approved_rows
                ],
                contents=contents,
            )
        if reverse:
            return plan
        assets = verify_assets()
        current = render(
            root, stack, plan["profile"], assets, diagnostics, publication=True
        )
        if current["blockers"] or encode(current) != encode(plan):
            reject("stale-equip-plan", "Refresh the reviewed equip plan.", 3)
        rows = []
        contents = {}
        for row in sorted(
            plan["directories"] + plan["proposedWrites"], key=lambda row: row["path"]
        ):
            path = (
                row["path"].removeprefix("skills/") if row["path"] != "skills" else "."
            )
            rows.append(dict(row, path=path))
            if row["action"] == "create":
                # Upstream bundles share one authenticated license in the wheel.
                if path.startswith("assets/skills/") and path.endswith("/LICENSE.txt"):
                    contents[path] = assets[LICENSE]
                else:
                    contents[path] = assets[path]
        return dict(plan, destination="skills", writeSet=rows, contents=contents)

    def checkpoint(point):
        if os.environ.get("FACTORY_FIXTURE_EQUIP_INTERRUPT") == point:
            reject(
                "equip-interrupted",
                "Fixture transaction interrupted. Recover using the reported run ID.",
            )

    try:
        if (
            not key
            or not re.fullmatch(r"[a-f0-9]{64}", key)
            or key == os.environ.get("FACTORY_FIXTURE_INIT_KEY")
        ):
            reject("operation-gated", "Configure a distinct fixture equip issuer.", 3)
        envelope, _ = document("equip plan", values["plan"])
        approval, _ = document("equip approval", values["approval"])
        transaction = reverse_setup if reverse else publish_setup
        outcome = transaction(
            values["workspace"],
            approval,
            prepare,
            run_id=values.get("run-id"),
            checkpoint=checkpoint,
            report=report,
            operation="equip",
        )
        report["equip"] = dict(
            runId=report["publication"]["runId"],
            dispatch=False,
            mode="fixture-only",
            discovered=sorted(
                skill["id"] for skill in envelope["plan"]["closure"]["skills"]
            ),
            outcome=outcome
            if reverse
            else ("equipped" if outcome == "published" else "already-equipped"),
        )
        if reverse:
            report["equip"].pop("discovered")
    except ScopeError as error:
        problem = error.diagnostic
        if problem["code"] in ("init-drift", "unsafe-init-journal"):
            problem = dict(problem, code=problem["code"].replace("init", "equip"))
        diagnostics.append(problem)
    except AssetError as error:
        diagnostics.append(
            ScopeError("equip-asset-pin-mismatch", str(error), 2).diagnostic
        )
    except OSError:
        diagnostics.append(
            ScopeError(
                "equip-filesystem-error",
                "A local equip filesystem operation could not complete.",
                5 if "publication" in report else 3,
            ).diagnostic
        )
    except (KeyError, TypeError, ValueError, RecursionError):
        diagnostics.append(
            ScopeError(
                "invalid-equip-input",
                "Review the equip plan and approval documents.",
                2,
            ).diagnostic
        )
    if publication := report.pop("publication", None):
        report.setdefault(
            "equip",
            dict(runId=publication["runId"], dispatch=False, mode="fixture-only"),
        )
        if reverse:
            return diagnostics, report
        base = ".agents" if "selection" in envelope["plan"] else "skills"
        report["writeSet"] = [
            dict(row, path=base if row["path"] == "." else base + "/" + row["path"])
            for row in report["writeSet"]
        ]
    return diagnostics, report
