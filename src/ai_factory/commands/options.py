"""Strict, placement-independent parsing of Factory invocations."""

from dataclasses import dataclass

from scout_core.storage_help import STORAGE_HELP

from .registry import COMMANDS

GLOBAL = {"json", "workspace"}
SWITCHES = {
    "force",
    "refresh",
    "evaluate",
    "all",
    "tui",
    "save",
    "interactive",
    "json",
    "from-selection",
    "offline",
    "catalog",
    "graph",
    "providers",
    "protect",
    "dry-run",
    "behavior-sample",
}
REPEATABLE = {
    "repo",
    "exclude",
    "goal",
    "agent",
    "include",
    "reuse",
    "defer",
    "profiles",
}
OPTIONS = (
    GLOBAL
    | {"dry-run"}
    | {option for rule in COMMANDS.values() for option in rule.allowed}
)


@dataclass(frozen=True)
class Invocation:
    command: str
    phase: str
    values: dict
    target: str | None = None


def tokenize(args, plan_switch):
    """Recognize long options, inline values and the end-of-options marker."""
    values = {}
    positionals = []
    remaining = iter(args)
    for arg in remaining:
        if arg == "--":
            positionals.extend(remaining)
            break
        if not arg.startswith("--"):
            if arg.startswith("-") and arg != "-":
                return None
            positionals.append(arg)
            continue
        name, sep, value = arg[2:].partition("=")
        if name not in OPTIONS or (name in values and name not in REPEATABLE):
            return None
        if name in SWITCHES or (name == "plan" and plan_switch):
            if sep:
                return None
            values[name] = True
            continue
        if not sep:
            value = next(remaining, None)
            if value is None or (value.startswith("-") and value != "-"):
                return None
        if not value and not (name == "repo" and sep):
            return None
        if name in REPEATABLE:
            values.setdefault(name, []).append(value)
        else:
            values[name] = value
    return values, positionals


def accepts(command, values):
    get = values.get
    if command in {"equip evaluate", "equip report", "equip install"}:
        if any(isinstance(v, str) and not v.strip() for v in values.values()):
            return False
    if command == "equip evaluate":
        return (
            len(values.keys() & {"pack", "skill", "path"}) <= 1
            and get("tier", "1") == "1"
        )
    if command in {"init apply", "init recover"}:
        inputs = values.keys() & {
            "plan",
            "approval",
            "assessment",
            "mapping",
            "design",
            "behavior-sample",
        }
        if "plan" in inputs:
            return inputs == {"plan", "approval"}
        return inputs - {"behavior-sample"} == {"assessment", "mapping", "design"}
    if command == "init plan":
        return bool(get("template")) != bool(get("assessment"))
    if command == "architecture render":
        return get("format") in {"html", "svg"}
    if command == "architecture dependencies":
        return get("format") in {None, "mermaid", "dot", "d2", "json"}
    if command == "preflight":
        return (
            (not get("ledger") or get("graph"))
            and sum(bool(get(flag)) for flag in ("providers", "graph", "protect")) <= 1
            and (
                not any(
                    get(flag)
                    for flag in ("check-policy", "check-proposal", "owner-review")
                )
                or get("protect")
            )
            and (not get("owner-review") or get("check-proposal"))
            and (
                not (get("provider-policy") or get("provider-inventory"))
                or get("providers")
            )
        )
    if command == "equip plan":
        return bool(values.get("profile")) != bool(values.get("from-selection"))
    if command == "equip install":
        if get("evaluate") and get("scope") != "project":
            return False
        return bool(get("pack")) and (
            (get("scope") == "project" and bool(get("workspace")))
            or (get("scope") == "global" and "workspace" not in values)
        )
    if COMMANDS[command].maintenance:
        return (
            sum(bool(get(mode)) for mode in ("plan", "apply", "resume")) == 1
            and bool(get("approval")) == bool(get("apply") or get("resume"))
            and bool(get("bundle")) == (command == "update" and bool(get("plan")))
        )
    return True


def parse_invocation(args):
    for plan_switch in (False, True):
        parsed = tokenize(args, plan_switch)
        if parsed is None:
            continue
        values, words = parsed
        if not words or not all(words):
            continue
        if words == ["init"]:
            words.append("apply")
            if not values.keys() & {"plan", "approval"}:
                values.setdefault("assessment", "assessment.json")
                values.setdefault("mapping", "mapping.json")
                values.setdefault("design", "reviewed.json")
        compound = any(name.startswith(words[0] + " ") for name in COMMANDS)
        count = 2 if compound else 1
        command = " ".join(words[:count])
        rule = COMMANDS.get(command)
        if rule is None or rule.maintenance != plan_switch:
            continue
        extra = {"dry-run"} if command == "design plan" else set()
        if (
            len(words) != count + bool(rule.target)
            or values.keys() - GLOBAL - set(rule.allowed) - extra
            or any(not values.get(name) for name in rule.required)
            or (
                rule.scope == "center"
                and command
                not in {
                    "status",
                    "doctor",
                    "equip plan",
                    "equip apply",
                    "equip recover",
                    "equip reverse",
                }
                and not values.get("workspace")
            )
            or (rule.scope in {"plan", "standalone"} and values.get("workspace"))
            or not accepts(command, values)
        ):
            continue
        if command in {
            "setup",
            "status",
            "doctor",
            "equip plan",
            "equip apply",
            "equip recover",
            "equip reverse",
            "equip status",
            "equip inspect",
            "equip recommend",
            "equip select",
            "equip reassess",
            "equip explain",
            "equip resolve",
        }:
            from .centers import project_paths

            project, center = project_paths(values.get("workspace"))
            if command == "setup":
                values["workspace"] = str(project)
                values["center"] = str(center)
            elif rule.scope == "center" and (
                "workspace" not in values or center.exists()
            ):
                values["workspace"] = str(center)
            elif "workspace" not in values:
                values["workspace"] = str(project)
        if command in {"equip evaluate", "equip report"}:
            values.setdefault("workspace", ".")
        if command == "equip evaluate":
            values.setdefault("tier", "1")
        repos = values.get("repo", [])
        if "" in repos:
            if command != "assess" or repos != [""]:
                continue
            values["repo"] = []
        phase = rule.phase
        if compound:
            phase = words[1]
        elif rule.maintenance:
            phase = next(
                mode for mode in ("plan", "apply", "resume") if values.get(mode)
            )
        return Invocation(command, phase, values, words[-1] if rule.target else None)
    return None


def command_help(args):
    if args and args[-1] not in ("--help", "-h"):
        return None
    topic = " ".join(args[:-1])
    names = [
        name
        for name in COMMANDS
        if not topic or name == topic or name.startswith(topic + " ")
    ]
    if not names:
        return None
    if topic in COMMANDS:
        rule = COMMANDS[topic]
        if rule.maintenance:
            target = f" <{rule.target}>" if rule.target else ""
            bundle = " --bundle <file>" if "bundle" in rule.allowed else ""
            return (
                f"Usage: factory {topic}{target} --workspace <path> [--json] "
                f"(--plan{bundle} | (--apply <plan> | --resume <run-id>) "
                "--approval <approval>)"
            )
        options = ["[--json]"]
        if rule.scope not in ("plan", "standalone"):
            options.append(
                "--workspace <path>"
                if rule.scope == "center"
                else "[--workspace <path>]"
            )
        for name in rule.allowed:
            if topic == "equip evaluate":
                if name == "pack":
                    options.append("[--pack NAME | --skill ID | --path DIR]")
                    continue
                if name in {"skill", "path"}:
                    continue
                if name == "tier":
                    options.append("[--tier 1]")
                    continue
            if topic == "equip plan" and name == "profile":
                options.append("--profile <profile> | --from-selection")
                continue
            if topic == "equip plan" and name == "from-selection":
                continue
            if name in rule.compatibility_options:
                continue
            flag = "--" + name + ("" if name in SWITCHES else f" <{name}>")
            if name not in rule.required + rule.help_required:
                flag = f"[{flag}]" + ("..." if name in REPEATABLE else "")
            options.append(flag)
        if topic == "design plan":
            options.append("[--dry-run]")
        lines = [rule.description, "", f"Usage: factory {topic}"]
        lines.extend("  " + option for option in options)
        if rule.help_notes:
            lines.extend(["", *rule.help_notes])
        return "\n".join(lines)
    if topic == "init":
        return (
            "Usage: factory init [--json] [--behavior-sample]\n"
            "Apply assessment.json, mapping.json and reviewed.json from the current directory.\n"
            "Override paths with --assessment, --mapping and --design.\n"
            "Factory archives inputs and plan in .evidence-scout/factory/init/.\n\n"
            "Commands\n" + "\n".join(
                f"  {name:<17}{COMMANDS[name].description}" for name in names
            )
        )
    usage = f"{topic} <subcommand>" if topic else "<command>"
    return "\n".join(
        [
            f"Usage: factory {usage} [options]",
            "",
            "Commands",
            *(f"  {name:<17}{COMMANDS[name].description}" for name in names),
            "",
            "Options",
            "  --json           Print a structured result",
            STORAGE_HELP,
            CENTER_HELP,
            "  -h, --help       Show help for a command",
            "",
            f"Example: factory {names[0] if topic else 'equip plan'} --help",
        ]
    )


CENTER_HELP = (
    "Standalone checkout or shared multi-repo root: .evidence-scout/factory\n"
    "Run from packages or select a sibling center with --workspace PATH."
)
