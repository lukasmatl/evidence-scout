"""Interactive owner review for the local fixture issuer."""

import json
import sys
import time
from pathlib import Path

from ..lifecycle.setup_transaction import authorize_init, reject
from ..planning.design import document
from ..utils.scope import Boundaries, ScopeError
from ..utils.serialization import encode
from .init_plan import plan_init


def approve(values):
    try:
        if not sys.stdin.isatty() or not sys.stderr.isatty():
            reject("owner-terminal-required", "Review approval in a terminal.", 3)
        envelope, _ = document("init plan", values["plan"])
        plan = envelope["plan"]
        sources = {
            name: str(Path(values[name]).absolute())
            for name in ("assessment", "mapping", "design")
        }
        diagnostics, current = plan_init(
            {**sources, "behavior-sample": "behaviorSample" in plan["inputs"]}
        )
        if current is None or any(item["exitCode"] for item in diagnostics):
            return diagnostics
        body = {
            k: plan[k]
            for k in ("workspace", "workspaceId", "destination", "inputs", "writeSet")
        }
        body.update(
            version=1,
            issuer="fixture-owner",
            operation="init apply",
            planSha256=plan["sha256"],
            expiresAt=int(time.time()) + 3600,
            documents=sources,
        )
        output = Path(values["output"]).absolute()
        with Boundaries() as stack:
            root = stack.open_workspace(Path.cwd())
            if encode(current) != encode(plan):
                reject("stale-init-plan", "Refresh the reviewed plan.", 3)
            print(json.dumps(body["writeSet"], indent=2), file=sys.stderr)
            print("Destination", root.path / plan["destination"], file=sys.stderr)
            print("Plan", plan["sha256"], file=sys.stderr)
            print("Type approve to authorize publication for one hour", file=sys.stderr)
            if sys.stdin.readline().strip() != "approve":
                reject("approval-declined", "Owner declined publication.", 3)
            authorize_init(root, envelope, body, current)
            parent = stack.open_workspace(output.parent)
            parent.write_new(output.name, encode(body), 0o600, fixed_mode=True)
        return diagnostics
    except ScopeError as error:
        return [error.diagnostic]
    except (OSError, KeyError, TypeError, ValueError):
        return [
            ScopeError(
                "approval-unavailable", "Check plan and new output path.", 2
            ).diagnostic
        ]
