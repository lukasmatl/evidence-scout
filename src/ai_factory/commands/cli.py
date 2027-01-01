"""Factory command-line entry point."""

import json
import sys
from pathlib import Path

from ..equip.bundled import bundled_catalog
from ..equip.equip_plan import plan_equip
from ..equip.equip_publication import equip_publication
from ..equip.inspect_skills import inspect_skills
from ..equip.install_skills import install_skills
from ..equip.recommend import recommend
from ..equip.resolve import resolve_skills
from ..equip.selection import select_skills
from ..initialization.init_plan import plan_init
from ..initialization.init_publication import init_publication
from ..lifecycle.inspection import inspect_status
from ..lifecycle.maintenance import update
from ..planning.assessment import assess
from ..planning.design import plan_design
from ..setup_all import setup_command
from ..skills.tool_prerequisites import prerequisite
from ..utils.diagnostics import command_result, diagnostic
from .options import command_help, parse_invocation


class DuplicateKey(ValueError):
    pass


def unique_object(items):
    result = {}
    for key, value in items:
        if key in result:
            raise DuplicateKey(key)
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError(f"Invalid JSON constant: {value}")


def design_inputs(invocation):
    """Validate basic input syntax before the design implementation is available."""
    for label in ("assessment", "mapping", "selection"):
        path = Path(invocation.values[label])
        try:
            if path.exists() and (path.is_symlink() or not path.is_file()):
                return diagnostic(
                    "invalid-input",
                    f"Use a regular local file for the {label} document.",
                )
            with path.open("rb") as stream:
                data = stream.read(1024 * 1024 + 1)
        except OSError:
            return diagnostic(
                "missing-design-input", f"Provide the local {label} document.", 3
            )
        if len(data) > 1024 * 1024:
            return diagnostic(
                "input-limit", f"The {label} document exceeds the input limit."
            )
        try:
            value = json.loads(
                data.decode("utf-8-sig"),
                parse_constant=reject_constant,
                object_pairs_hook=unique_object,
            )
        except DuplicateKey:
            return diagnostic("duplicate-key", "An input JSON object repeats a key.")
        except (ValueError, RecursionError):
            return diagnostic(
                "invalid-json", f"Use valid JSON in the {label} document."
            )
        if not isinstance(value, dict):
            return diagnostic(
                "invalid-input", f"The {label} document must be an object."
            )
    return None


def dispatch(invocation):
    if invocation.command in (
        "scout require",
        "archify require",
        "dependency-cruiser require",
    ):
        return prerequisite(
            invocation.command.split()[0], invocation.values.get("operation", "version")
        )
    if invocation.command == "design plan":
        problem = design_inputs(invocation)
        if problem:
            return [problem]
        if invocation.values.get("dry-run"):
            return [
                diagnostic(
                    "dry-run-stub",
                    "Input syntax checked. Design planning is unavailable.",
                    0,
                )
            ]
    return [
        diagnostic(
            "command-unavailable", f"{invocation.command} is not implemented yet."
        )
    ]


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    help_text = command_help(args)
    if help_text is not None:
        print(help_text)
        return 0
    invocation = parse_invocation(args)
    if invocation is None or (
        invocation.command == "setup"
        and invocation.values.keys() & {"json", "runner-draft"}
        and not invocation.values.get("all")
    ):
        diagnostics = [
            diagnostic("invalid-invocation", "Invalid command, scope or options.", 64)
        ]
        result = command_result(None, "parse", diagnostics)
        use_json = "--json" in args
    else:
        values = invocation.values
        if invocation.command == "setup":
            if values.get("tui") and values.keys() & {"all", "json", "runner-draft"}:
                print("--tui conflicts with --all, --json and --runner-draft")
                return 2
            if not values.get("all"):
                from ..setup_all import launch_wizard

                return launch_wizard(
                    Path(values.get("workspace", ".")),
                    values.get("prd"),
                    dry_run=values.get("dry-run", False),
                )
            return setup_command(values)
        storage_error = None
        if invocation.command in {
            "equip status",
            "equip reassess",
            "equip inspect",
            "equip recommend",
            "equip explain",
            "equip resolve",
            "equip select",
            "assess",
        } and not values.get("dry-run"):
            from scout_core.storage import initialize_workspace_directory

            from ..utils.scope import Boundaries, ScopeError

            try:
                with Boundaries() as stack:
                    root = stack.open_workspace(
                        values.get("workspace", "."), depth_limit=True
                    )
                    initialize_workspace_directory("factory", root.path)
            except ScopeError as error:
                storage_error = error.diagnostic
            except (ValueError, OSError) as error:
                storage_error = diagnostic("factory-storage", str(error), 2)
        if invocation.command in {"equip evaluate", "equip report"}:
            from ..equip.evaluate import evaluate
            from ..evaluation.storage import read_run

            reading = invocation.command == "equip report"
            diagnostics = []
            comparison = None
            summary = None
            try:
                root = Path(values.get("workspace", ".")).resolve()
                if reading:
                    run = read_run(root, values.get("run-id"))
                else:
                    run = evaluate(
                        root,
                        skill=values.get("skill"),
                        pack=values.get("pack"),
                        path=values.get("path"),
                        tier=int(values.get("tier", 1)),
                        refresh=values.get("refresh", False),
                    )
                data = json.loads((run / "summary.json").read_bytes())
                findings = json.loads((run / "findings.json").read_bytes())["targets"]
                for target in data["targets"]:
                    target["findings"] = findings[target["targetId"]]
                    decision = target["decision"]
                    if decision != "pass":
                        kind = target["failureKind"] or decision
                        code = (
                            0
                            if reading or decision == "warn"
                            else (4 if decision == "incomplete" else 2)
                        )
                        diagnostics.append(
                            diagnostic(kind, f"{target['origin']}: {kind}", code)
                        )
                if reading and values.get("compare"):
                    from ..evaluation.compare import compare, load_report

                    old = read_run(root, values["compare"])
                    comparison = compare(load_report(old), load_report(run))
                summary = data
            except FileNotFoundError:
                diagnostics = [
                    diagnostic(
                        "missing-run",
                        "Evaluation run or history missing. Run equip evaluate first."
                        if reading
                        else "Check the selected skill directory.",
                        2,
                    )
                ]
            except (OSError, ValueError, RuntimeError, KeyError, TypeError):
                diagnostics = [
                    diagnostic(
                        "evaluation-error",
                        "Check the generated run ID and stored report."
                        if reading
                        else "Check workspace, targets and storage.",
                        2 if reading else 4,
                    )
                ]
            result = command_result(invocation.command, invocation.phase, diagnostics)
            if summary:
                result["evaluation"] = summary
            if comparison:
                result["comparison"] = comparison
        elif storage_error:
            diagnostics = [storage_error]
            result = command_result(invocation.command, invocation.phase, diagnostics)
        elif invocation.command in (
            "architecture generate",
            "architecture render",
            "architecture dependencies",
        ):
            from .architecture import architecture

            diagnostics, report = architecture(invocation.command, invocation.values)
            result = command_result(invocation.command, invocation.phase, diagnostics)
            result.update(report)
        elif invocation.command in ("equip status", "equip reassess"):
            diagnostics, report = resolve_skills(invocation.values, reassessing=True)
            result = command_result(invocation.command, invocation.phase, diagnostics)
            result.update(report)
        elif invocation.command == "equip resolve":
            diagnostics, report = resolve_skills(invocation.values)
            result = command_result(invocation.command, invocation.phase, diagnostics)
            result.update(report)
        elif invocation.command == "equip select":
            diagnostics, report = select_skills(invocation.values)
            result = command_result(invocation.command, invocation.phase, diagnostics)
            result.update(report)
        elif invocation.command in ("equip recommend", "equip explain"):
            diagnostics, report = recommend(invocation.values)
            if invocation.command == "equip explain" and not diagnostics:
                rows = [
                    row
                    for row in report["recommendations"]
                    if row["skillId"] == invocation.target
                ]
                report = dict(recommendations=rows)
                if not rows:
                    diagnostics.append(
                        diagnostic(
                            "unknown-skill", f"Unknown skill {invocation.target}", 2
                        )
                    )
            result = command_result(invocation.command, invocation.phase, diagnostics)
            result.update(report)
        elif invocation.command == "equip inspect":
            diagnostics, items = inspect_skills(invocation.values.get("workspace", "."))
            result = command_result(invocation.command, invocation.phase, diagnostics)
            result["installations"] = items
        elif invocation.command == "equip catalog":
            diagnostics, skills = bundled_catalog()
            result = command_result(invocation.command, invocation.phase, diagnostics)
            if skills:
                result["catalog"] = skills
        elif invocation.command == "equip install":
            summary = {}
            diagnostics, installation = install_skills(invocation.values, summary)
            result = command_result(invocation.command, invocation.phase, diagnostics)
            if summary:
                result["evaluation"] = summary
            if installation:
                result["installation"] = installation
        elif invocation.command == "assess":
            diagnostics, assessment = assess(invocation.values)
            result = command_result(invocation.command, invocation.phase, diagnostics)
            result["assessment"] = assessment
        elif invocation.command == "design plan" and not invocation.values.get(
            "dry-run"
        ):
            diagnostics, design = plan_design(invocation.values)
            result = command_result(invocation.command, invocation.phase, diagnostics)
            result.update(design)
        elif invocation.command in ("init plan", "equip plan"):
            planner = plan_init if invocation.command == "init plan" else plan_equip
            diagnostics, plan = planner(invocation.values)
            result = command_result(invocation.command, invocation.phase, diagnostics)
            if plan is not None:
                result["plan"] = plan
        elif invocation.command in ("init apply", "init recover"):
            diagnostics, publication = init_publication(invocation.values)
            result = command_result(invocation.command, invocation.phase, diagnostics)
            result.update(publication)
        elif invocation.command in ("equip apply", "equip recover", "equip reverse"):
            diagnostics, publication = equip_publication(
                invocation.values, reverse=invocation.command == "equip reverse"
            )
            result = command_result(invocation.command, invocation.phase, diagnostics)
            result.update(publication)
        elif invocation.command in ("update", "rollback", "remove"):
            diagnostics, maintenance = update(
                invocation.values, invocation.command, invocation.target
            )
            result = command_result(invocation.command, invocation.phase, diagnostics)
            result.update(maintenance)
        elif invocation.command in ("status", "doctor"):
            diagnostics, inspection = inspect_status(
                invocation.values["workspace"], doctor=invocation.command == "doctor"
            )
            result = command_result(invocation.command, invocation.phase, diagnostics)
            result["inspection"] = inspection
        else:
            diagnostics = dispatch(invocation)
            result = command_result(invocation.command, invocation.phase, diagnostics)
        use_json = invocation.values.get("json", False)
    if use_json:
        print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    else:
        message = "\n".join([result["status"], *(d["message"] for d in diagnostics)])
        if invocation and invocation.command == "equip select" and not diagnostics:
            message = json.dumps(result["selection"], ensure_ascii=False, indent=2)
        if "resolution" in result:
            message += "\n" + json.dumps(result["resolution"], indent=2)
        for row in result.get("recommendations", []):
            message += "\n" + (
                f"{row['skillId']} {row['recommendation']} ({row['relevance']})"
            )
            if invocation.command == "equip explain":
                for reason in row["reasons"]:
                    message += f"\n  {reason}"
                for alternative in row["alternatives"]:
                    message += f"\n  Compare factory equip explain {alternative}"
        if "assessment" in result:
            lines = [message]
            for repo in result["assessment"]["repositories"]:
                if scout := repo.get("scout"):
                    lines.append(
                        f"{repo['id']} · Scout index {scout['index']} · "
                        f"{scout['freshness']} · {scout['scanScope']} scan · "
                        f"{scout['files']} indexed files"
                    )
                for item in repo["findings"]:
                    lines.append(
                        f"{repo['id']}/{item['sourcePath']} — {item['code']} "
                        f"({item['confidence']}; {item['affectedAction']}). "
                        f"{item['recommendedFix']} {' '.join(item['unknowns'])}"
                    )
            message = "\n".join(lines)
        if "design" in result:
            lines = [message]
            for repo in result["design"]["repositories"]:
                lines.append(
                    f"{repo['id']} · Suggested preset {repo['recommendedPreset']}"
                )
                for item in repo["recommended"]:
                    lines.append(
                        f"  Suggest {item['action']} {item['id']} · {item['why']}"
                    )
                for choice in repo["choices"]:
                    detail = ", ".join(choice["files"])
                    if reference := choice.get("reference"):
                        detail = reference["path"]
                        if "section" in reference:
                            detail += "#" + reference["section"]
                    if choice.get("revisitWhen"):
                        detail = choice["revisitWhen"]
                    lines.append(
                        f"  {choice['action']} {choice['id']} {detail}".rstrip()
                    )
                lines.extend(repo["coverageLost"])
            for file in result["design"]["fileDiff"]:
                lines.append(f"  {file['path']} · {file['sha256']}")
            for group, items in result.get("catalogGroups", {}).items():
                lines.append(group)
                lines.extend(f"  {item['id']} · {item['why']}" for item in items)
            lines.append("Planning only. Execution is disabled.")
            message = "\n".join(lines)
        if invocation and invocation.command == "init plan" and "plan" in result:
            message += "\n" + "\n".join(
                f"{row['action']} {row['path']} · {row.get('sha256', '')}"
                for row in result["plan"]["writeSet"]
            )
        if invocation and invocation.command == "equip plan" and "plan" in result:
            plan = result["plan"]
            lines = [message, f"Profile {plan['profile']}"]
            for role in plan["roles"]:
                lines.append(f"{role['id']} · {', '.join(role['skillIds'])}")
            for tool in plan["tools"]:
                lines.append(
                    f"{tool['id']} · {tool['requirement']} · {tool['reportedState']}"
                )
            lines.extend(
                f"{row['action']} {row['path']} · {row['sha256']}"
                for row in plan["proposedWrites"]
            )
            lines.append("Planning only. Execution is disabled.")
            message = "\n".join(lines)
        if "installations" in result:
            lines = map(json.dumps, result["installations"])
            message = "\n".join(lines) or "No skills found"
        if skills := result.get("catalog"):
            message = "\n".join(
                f"{item['id']} ({item['pack']}) {json.dumps(item['metadata'])}"
                for item in skills
            )
        if diff := result.get("comparison"):
            message += f"\nOld {diff['oldRunId']} · New {diff['newRunId']}"
            message += "\n" + ", ".join(f"{k} {v}" for k, v in diff["counts"].items())
            for flag in diff["changes"]:
                message += f"\nChanged {flag}"
            for row in diff["findings"]:
                message += (
                    f"\n{row['status']} {row['side']} {row['origin']} "
                    f"{row['skillId']} {row['scope']} {row['check']} "
                    f"{row['fingerprint']} ×{row['count']}"
                )
        if summary := result.get("evaluation"):
            message += f"\nRun {summary['runId']} · {summary['decision']}"
            for target in summary["targets"]:
                coverage = target["coverage"]
                message += (
                    f"\n{target['scope']} {target['origin']} ({target['skillId']}) "
                    f"· {target['decision']}"
                    f" · coverage {coverage['completed']}/{coverage['required']}"
                )
                for finding in target["findings"]:
                    message += "\n" + json.dumps(finding, ensure_ascii=False)
        if installation := result.get("installation"):
            action = "Would copy" if installation["dryRun"] else "Copied"
            count = len(installation["skills"])
            message += f"\n{action} {count} skills to {installation['destination']}"
        if inspection := result.get("inspection"):
            message += "\n" + "\n".join(
                f"{row['operation']} {row['runId']} · {row['state']}"
                for row in inspection["operations"]
            )
        if publication := result.get("publication"):
            message += f"\nRun {publication['runId']} · {publication['destination']}"
            if outcome := publication.get("outcome"):
                message += f" · {outcome}"
        if equip := result.get("equip"):
            message += f"\nRun {equip['runId']}"
            if outcome := equip.get("outcome"):
                message += f" · {outcome}"
        if result["exitCode"] == 64:
            print(message, "\n" + command_help([]), file=sys.stderr)
        else:
            print(message)
    return result["exitCode"]
