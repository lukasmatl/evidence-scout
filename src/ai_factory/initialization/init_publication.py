"""CLI adapter for approved init publication and recovery."""

import os
import re

from ..lifecycle.setup_transaction import publish_init, reject
from ..planning.design import document
from ..utils.scope import ScopeError
from .init_plan import plan_init


def init_publication(values):
    diagnostics = []
    report = {}
    key = os.environ.get("FACTORY_FIXTURE_INIT_KEY")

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
            # Preserve the specific static evidence diagnostics.
            raise ScopeError("stale-init-plan", "Refresh the reviewed plan.", 3)
        return current

    def checkpoint(point):
        if os.environ.get("FACTORY_FIXTURE_INIT_INTERRUPT") == point:
            reject(
                "init-interrupted",
                "Fixture transaction interrupted. Recover using the reported run ID.",
            )

    try:
        if not key or not re.fullmatch(r"[a-f0-9]{64}", key):
            reject("operation-gated", "Configure the fixture init issuer.", 3)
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
            key,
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
