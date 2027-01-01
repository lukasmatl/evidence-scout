"""CLI adapter for direct and approved init publication and recovery."""

import os

from ..lifecycle.setup_transaction import publish_init, publish_setup, reject
from ..planning.design import document, document_bytes
from ..utils.diagnostics import command_result
from ..utils.scope import ScopeError, digest
from ..utils.serialization import encode
from .init_plan import file_record, plan_init, write_manifest


def direct_plan(values, diagnostics):
    problems, plan = plan_init(values, publication=True)
    diagnostics.extend(problems)
    if plan is None or any(item["exitCode"] for item in diagnostics):
        raise ScopeError("invalid-init-input", "Refresh the initialization inputs.", 3)
    preview = command_result("init plan", "plan", diagnostics)
    preview["plan"] = plan
    files = list(plan["files"])
    for name in ("assessment", "mapping", "design"):
        _, raw = document_bytes(name, values[name])
        key = "reviewedDesign" if name == "design" else name
        if digest(raw) != plan["inputs"][key]:
            raise ScopeError(
                "stale-init-plan", "Input changed during initialization.", 3
            )
        filename = "reviewed" if name == "design" else name
        files.append(file_record(f"init/{filename}.json", raw.decode("utf-8")))
    files.append(file_record("init/plan.json", encode(preview).decode()))
    rows = write_manifest(files, [])
    for row in rows:
        if row["path"] == "init":
            row["mode"] = 0o700
        elif row["path"].startswith("init/"):
            row["mode"] = 0o600
    return dict(
        plan,
        writeSet=rows,
        sha256=digest(encode(rows)),
        contents={row["path"]: row["content"].encode() for row in files},
    )


def init_publication(values):
    diagnostics = []
    report = {}

    def refresh(plan, sources):
        problems, current = plan_init(
            {
                **sources,
                "destination": plan["destination"],
                "behavior-sample": "behaviorSample" in plan["inputs"],
            },
            publication=True,
        )
        diagnostics.extend(problems)
        if current is None or any(problem["exitCode"] for problem in problems):
            raise ScopeError("stale-init-plan", "Refresh the reviewed plan.", 3)
        return current

    def checkpoint(point):
        if os.environ.get("FACTORY_FIXTURE_INIT_INTERRUPT") == point:
            reject(
                "init-interrupted",
                "Fixture transaction interrupted. Recover using the reported run ID.",
            )

    try:
        if "plan" not in values:
            outcome = publish_setup(
                ".",
                None,
                lambda root, stack: direct_plan(values, diagnostics),
                run_id=values.get("run-id"),
                checkpoint=checkpoint,
                report=report,
                operation="init",
            )
            report["publication"]["outcome"] = outcome
            return diagnostics, report
        envelope, _ = document("init plan", values["plan"])
        try:
            approval, _ = document("init approval", values["approval"])
        except ScopeError as error:
            if error.diagnostic["code"] == "missing-design-input":
                reject(
                    "missing-init-approval",
                    "Provide the local init approval document.",
                    3,
                )
            raise
        outcome = publish_init(
            ".",
            envelope,
            approval,
            refresh,
            run_id=values.get("run-id"),
            checkpoint=checkpoint,
            report=report,
        )
        report["publication"]["outcome"] = outcome
    except ScopeError as error:
        if not any(problem["exitCode"] for problem in diagnostics):
            diagnostics.append(error.diagnostic)
    except OSError:
        diagnostics.append(
            ScopeError(
                "init-filesystem-error",
                "A local init filesystem operation could not complete.",
                5 if "publication" in report else 3,
            ).diagnostic
        )
    except (KeyError, TypeError, ValueError, RecursionError):
        diagnostics.append(
            ScopeError(
                "invalid-init-input", "Review the init plan and approval documents."
            ).diagnostic
        )
    return diagnostics, report
