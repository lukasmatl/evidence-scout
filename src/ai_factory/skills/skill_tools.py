"""Installed Python entry point for skill helper commands."""

import argparse
import json
import sys

from .commercial import validate_command
from .skill_artifacts import validate_artifact
from .skill_input import require_input
from .skill_tickets import encode, export_tickets, preview_tickets
from .skill_verify import assess_verification
from .tool_prerequisites import prerequisite


def main():
    try:
        args = sys.argv[1:]
        if args and args[0] == "commercial":
            result = validate_command(args[1:])
            print(json.dumps(result, allow_nan=False))
            return int(result["status"] != "ready")
        if args and args[0] == "require-code-scout":
            require_input(
                len(args) == 2 and args[1].strip(), "Expected one Scout operation"
            )
            diagnostics = prerequisite("scout", args[1])
            if diagnostics:
                item = diagnostics[0]
                print(f"{item['code']}: {item['message']}", file=sys.stderr)
                return 1
            print(json.dumps({"operation": args[1], "available": True}, indent=2))
            return 0
        if args and args[0] == "export-tickets":
            parser = argparse.ArgumentParser(
                add_help=False, allow_abbrev=False, exit_on_error=False
            )
            parser.add_argument("plan", nargs="?")
            parser.add_argument("--approval")
            parser.add_argument("--output")
            options, unknown = parser.parse_known_args(args[1:])
            require_input(not unknown and options.plan, "Expected one ticket plan")
            if options.approval is None and options.output is None:
                sys.stdout.buffer.write(encode(preview_tickets(options.plan)))
            else:
                require_input(
                    options.approval
                    and options.approval.strip()
                    and options.output
                    and options.output.strip(),
                    "Export requires approval and a fresh output directory",
                )
                export_tickets(options.plan, options.approval, options.output)
            return 0
        if args and args[0] == "assess-verification":
            parser = argparse.ArgumentParser(
                add_help=False, allow_abbrev=False, exit_on_error=False
            )
            for name in (
                "workspace",
                "story",
                "packet",
                "map-digest",
                "capture",
                "review",
                "review-digest",
            ):
                parser.add_argument("--" + name)
            parser.add_argument("--provider", action="append")
            options, unknown = parser.parse_known_args(args[1:])
            require_input(not unknown, "Unknown verification option")
            providers = options.provider or ["code-scout"]
            require_input(
                len(providers) == 1, "Specify exactly one verification provider"
            )
            provider = providers[0]
            require_input(
                provider in ("local", "code-scout"),
                "Expected verification provider local or code-scout",
            )
            message = "Expected workspace, story, packet, map-digest"
            if provider == "code-scout":
                message = "Expected workspace, story, packet, map-digest and capture"
            else:
                message = "Expected workspace, story, packet and map-digest"
            require_input(
                all(
                    value and value.strip()
                    for value in (
                        options.workspace,
                        options.story,
                        options.packet,
                        options.map_digest,
                    )
                ),
                message,
            )
            if provider == "local":
                require_input(
                    all(
                        value is None
                        for value in (
                            options.capture,
                            options.review,
                            options.review_digest,
                        )
                    ),
                    "Local verification cannot use capture, review or review-digest",
                )
            else:
                require_input(options.capture and options.capture.strip(), message)
            report = assess_verification(
                options.workspace,
                options.story,
                options.packet,
                options.map_digest,
                provider,
                options.capture,
                options.review,
                options.review_digest,
            )
            sys.stdout.buffer.write(encode(report))
            return int(report["acceptance"] != "accepted")
        require_input(
            args and args[0] == "validate-artifact",
            "Usage: python -m ai_factory.skill_tools "
            "<validate-artifact|export-tickets|assess-verification|require-code-scout>",
        )
        histories = [[]]
        for arg in args[1:]:
            if arg == "--related-history":
                histories.append([])
            else:
                require_input(not arg.startswith("-"), "Unknown artifact option")
                histories[-1].append(arg)
        require_input(all(histories), "Each history requires at least one revision")
        record = validate_artifact(histories[0], histories[1:])
        print(
            json.dumps(
                {key: record[key] for key in ("id", "revision", "digest")}, indent=2
            )
        )
        return 0
    except (ValueError, OSError, argparse.ArgumentError) as exc:
        print(exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
