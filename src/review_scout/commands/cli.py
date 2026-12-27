"""Read-only Review Scout command line."""

import argparse
import json
import re
import sys
from pathlib import Path

from code_scout.core.errors import CodeScoutError
from review_scout.findings.claims import validate_claims
from review_scout.findings.observations import review_git, review_run
from review_scout.investigator import metadata, run_model
from review_scout.model_context import read_spec
from review_scout.planning.bundles import plan_git, plan_run
from review_scout.planning.context import EvidencePackLimits, budget, context
from review_scout.planning.impact import inspect_impact
from review_scout.planning.receipts import inspect_receipt
from review_scout.planning.rules import load_rules


def parse(argv):
    parser = argparse.ArgumentParser(prog="review-scout")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("plan", "context", "review"):
        command = commands.add_parser(name, allow_abbrev=False)
        selector = command.add_mutually_exclusive_group(required=True)
        selector.add_argument("--staged", action="count", default=0)
        selector.add_argument("--base", action="append")
        selector.add_argument("--run-id", action="append")
        command.add_argument("--workspace", default=".")
        command.add_argument("--rules", type=Path)
        command.add_argument("--format", choices=("text", "json"), default="text")
        if name == "context":
            command.add_argument("--bundle", required=True)
            command.add_argument("--max-characters", type=int, default=16000)
        if name == "review":
            command.add_argument("--claims", type=Path)
            command.add_argument("--llm", action="count", default=0)
            command.add_argument("--profile", action="append", default=[])
            command.add_argument("--allow-remote", action="count", default=0)
            command.add_argument("--spec", type=Path)
    args = parser.parse_args(argv)
    if args.command == "review":
        if (
            args.llm > 1
            or args.allow_remote > 1
            or len(args.profile) > 1
            or ((args.spec or args.allow_remote) and not (args.llm or args.profile))
        ):
            parser.error("Invalid investigation options")
        if args.profile:
            from scout_core.config import ConfigError, profile_target

            try:
                profile_target(args.profile[0])
            except ConfigError:
                parser.error("Unknown or invalid profile")
    values = args.base or args.run_id or [True] * args.staged
    if len(values) != 1 or not values[0] or getattr(args, "max_characters", 1) <= 0:
        parser.error("expected a single selector and positive budget")
    if args.command == "context" and not re.fullmatch(r"[a-f0-9]{64}", args.bundle):
        parser.error("expected a lowercase SHA-256 bundle ID")
    return args


def inspect(args, root):
    if getattr(args, "spec", None):
        spec = read_spec(root, args.spec)
    manifest = load_rules(root, args.rules)
    selection = None
    if args.run_id:
        receipt = inspect_receipt(root, args.run_id[0])
        plan = plan_run(receipt, manifest[0])
        report = review_run(receipt, manifest[0])
    else:
        view = inspect_impact(
            root, staged=bool(args.staged), base_ref=args.base[0] if args.base else None
        )
        selection = view.selection
        plan = plan_git(view, manifest)
        report = review_git(plan, view.dependencies)
    common = {
        key: report[key] for key in ("scope", "status", "coverage", "limitations")
    }
    if args.command == "plan":
        report = dict(plan, **common, schema="review-plan/1")
    elif args.command == "context":
        result = context(
            plan,
            args.bundle,
            selection.changes if selection else None,
            args.max_characters,
        )
        report = common | result
        if common["status"] == "incomplete":
            report["status"] = "incomplete"
    elif args.claims is not None:
        report = validate_claims(report, root, args.claims, selection)
    if args.command == "review" and (args.llm or args.profile):
        report = run_model(report, plan, selection, spec if args.spec else None, args)
    if getattr(args, "spec", None):
        try:
            if read_spec(root, args.spec) != spec:
                raise ValueError
        except ValueError as error:
            raise CodeScoutError("Spec changed during inspection") from error
    if args.run_id and inspect_receipt(root, args.run_id[0]) != receipt:
        raise CodeScoutError("Retained evidence changed during inspection")
    if args.rules:
        try:
            current = load_rules(root, args.rules)
        except ValueError as error:
            raise CodeScoutError(
                "Rules became unavailable during inspection"
            ) from error
        if current != manifest:
            raise CodeScoutError("Rules changed during inspection")
    if selection:
        selection.recheck(root)
    return report


def main(argv=None):
    try:
        args = parse(argv)
        root = Path(args.workspace).expanduser().resolve()
        if not root.is_dir():
            raise ValueError("invalid workspace")
        report = inspect(args, root)
    except SystemExit as error:
        return error.code
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2
    except (CodeScoutError, OSError) as error:
        print(error, file=sys.stderr)
        report = dict(
            schema="review/1"
            if args.command == "review"
            else f"review-{args.command}/1",
            scope={"base": args.base[0]}
            if args.base
            else ({"run": args.run_id[0]} if args.run_id else {"staged": True}),
            status="incomplete",
            coverage=dict(required="unknown", dependencies="unknown"),
            limitations=[str(error)],
        )
        if args.command == "review":
            report.update(
                execution="none", evidence=[], observations=[], findings=[], rejected=[]
            )
        elif args.command == "plan":
            report.update(bundles=[], excluded_paths=[])
        else:
            report.update(
                bundle_id=args.bundle,
                evidence=[],
                budget=budget(EvidencePackLimits(max_characters=args.max_characters)),
                omissions=[],
            )
    if args.command == "review" and (args.llm or args.profile):
        report.setdefault("investigation", metadata(args))
    if args.format == "json":
        print(json.dumps(report, sort_keys=True))
    else:
        for key, value in report.items():
            print(f"{key}: {json.dumps(value, indent=2)}")
    return int(report["status"] == "incomplete")
