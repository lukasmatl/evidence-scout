"""Capture the installed TypeScript distribution using synthetic, disposable inputs."""

import argparse
import base64
import hashlib
import hmac
import json
import os
import shutil
import stat
import subprocess
import tempfile
import time
from pathlib import Path


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def save(path, value):
    path.write_text(canonical(value))


def snapshot(root):
    return {
        str(path.relative_to(root)): {
            "mode": stat.S_IMODE(path.stat().st_mode),
            "bytes": base64.b64encode(path.read_bytes()).decode(),
        }
        for path in sorted(root.rglob("*"))
        if path.is_file() and not path.is_symlink()
    }


def seed(root):
    repo = root / "checkout"
    (repo / ".git").mkdir(parents=True)
    (repo / ".git/HEAD").write_text("ref: refs/heads/fixture\n")
    (repo / "README.md").write_text(
        "# Fixture\n\n## Setup\n\nFixture launch instructions.\n"
    )
    (repo / "GUIDE.md").write_text("# Guide\n\n## Setup\n\nReviewed procedure.\n")
    save(repo / "tsconfig.json", {})
    save(
        repo / "package.json",
        {"scripts": {"test": "touch ../executed", "dev": "touch ../executed"}},
    )
    save(repo / "package-lock.json", {"lockfileVersion": 3})
    save(
        root / "mapping.json",
        {
            "version": 1,
            "workspaceId": "fixture",
            "repositories": [{"id": "web", "path": "checkout"}],
        },
    )
    save(
        root / "selection.json",
        {
            "version": 1,
            "repositories": [
                {
                    "id": "web",
                    "include": ["tasks", "unit", "architecture"],
                    "reuse": {"api": "GUIDE.md#setup"},
                    "exclude": ["browser"],
                }
            ],
        },
    )


def capture(distribution, node, output, *, python_factory=None, qualify=False):
    raw, normalized, images, cutover = {}, {}, {}, {}
    with tempfile.TemporaryDirectory(prefix="factory-baseline-") as temporary:
        scratch = Path(temporary).resolve()
        copied = scratch / "distribution"
        shutil.copytree(distribution, copied, symlinks=True)
        for path in copied.rglob("*"):
            if path.is_symlink() and not path.resolve().is_relative_to(copied):
                raise ValueError(f"External distribution link: {path.name}")
        root = scratch / "workspace"
        root.mkdir()
        home = scratch / "home"
        home.mkdir()
        bin_dir = scratch / "bin"
        bin_dir.mkdir()
        (bin_dir / "node").symlink_to(node)
        env = {
            "HOME": str(home),
            "PATH": str(bin_dir),
            "TMPDIR": str(scratch),
            "LC_ALL": "C",
        }
        key = bytes(32)  # Public synthetic fixture key; never use for real approvals.
        env["FACTORY_FIXTURE_INIT_KEY"] = key.hex()
        equip_key = bytes([1]) * 32
        env["FACTORY_FIXTURE_EQUIP_KEY"] = equip_key.hex()
        env.update(
            {
                f"FACTORY_FIXTURE_{op}_KEY": key.hex()
                for op in ("UPDATE", "REMOVE", "ROLLBACK")
            }
        )
        cli = copied / "apps/cli/dist/index.js"
        helper = copied / "packages/core/dist/skill-tools.js"

        def run(name, args, *, entry=cli, extra=None):
            prefix = [str(node), str(entry)]
            if python_factory:
                prefix = (
                    [str(python_factory)]
                    if entry == cli
                    else [
                        str(python_factory.with_name("python")),
                        "-m",
                        "ai_factory.skills.skill_tools",
                    ]
                )
            result = subprocess.run(
                [*prefix, *args],
                cwd=root,
                env={**env, **(extra or {})},
                capture_output=True,
                timeout=30,
            )
            stdout, stderr = result.stdout.decode(), result.stderr.decode()
            raw[name] = {
                "entry": str(entry.relative_to(copied)),
                "argv": args,
                "exit": result.returncode,
                "stdout": stdout,
                "stderr": stderr,
            }
            try:
                value = json.loads(stdout)
            except json.JSONDecodeError:
                value = None
            normalized[name] = {
                "exit": result.returncode,
                "keys": sorted(value or {}),
                "diagnostics": [
                    d["code"] for d in (value or {}).get("diagnostics", [])
                ],
                "status": (value or {}).get("status"),
            }
            return value

        def call(name, *args, extra=None):
            return run(name, ["--json", *args], extra=extra)

        def sign(path, claims, signing_key=key):
            signature = hmac.new(
                signing_key, (canonical(claims) + "\n").encode(), hashlib.sha256
            ).hexdigest()
            save(root / path, {**claims, "signature": signature})

        commands = [
            "assess",
            "design plan",
            "init plan",
            "init apply",
            "init recover",
            "equip plan",
            "equip apply",
            "equip recover",
            "equip reverse",
            "status",
            "doctor",
            "update",
            "remove",
            "rollback",
            "scout require",
            "archify require",
            "dependency-cruiser require",
            "architecture generate",
            "architecture diagnose",
            "architecture render",
            "architecture check",
            "architecture dependencies",
            "architecture diff",
        ]
        run("help", ["--help"])
        run("version", ["--version"])
        for command in commands:
            run("help-" + command.replace(" ", "-"), [*command.split(), "--help"])
        call("unknown-command", "unknown")
        call("unknown-option", "assess", "--bogus")
        run("terminal-invalid", ["unknown"])
        call("missing-flag", "init", "apply")
        call("missing-scout", "scout", "require", "--operation", "factory-story")
        call("missing-archify", "archify", "require", "--operation", "generate")
        call("missing-dependency-cruiser", "dependency-cruiser", "require")
        for command, args in [
            ("usage", []),
            ("require-code-scout", ["factory-story"]),
            ("validate-artifact", ["missing.json"]),
            ("export-tickets", ["missing.json"]),
            ("assess-verification", []),
        ]:
            run("helper-" + command, [command, *args], entry=helper)
        seed(root)
        images["repository-before"] = snapshot(root / "checkout")
        images["fresh-inputs"] = snapshot(root)
        assessment = call("assess", "assess", "--workspace", ".", "--repo", "checkout")
        # Keep the existing lifecycle fixture independent from the multi-root probe.
        for name in ("api", "off-scope"):
            (root / name / ".git").mkdir(parents=True)
        save(root / "api/global.json", {})
        (root / "api/sample.csproj").write_text("<Project />")
        (root / "off-scope/package.json").write_text("{ invalid")
        images["assessment-multi-before"] = snapshot(root)
        call(
            "assess-multi",
            "assess",
            "--workspace",
            ".",
            "--repo",
            "checkout",
            "--repo",
            "api",
            "--exclude",
            "checkout/README.md",
            "--exclude",
            "off-scope",
        )
        images["assessment-multi-after"] = snapshot(root)
        shutil.rmtree(root / "api")
        shutil.rmtree(root / "off-scope")
        save(root / "assessment.json", assessment)
        design_args = [
            "design",
            "plan",
            "--assessment",
            "assessment.json",
            "--mapping",
            "mapping.json",
            "--selection",
            "selection.json",
        ]
        call(
            "missing-evidence",
            *[a if a != "assessment.json" else "missing.json" for a in design_args],
        )
        (root / "malformed.json").write_text("{")
        call(
            "malformed-evidence",
            *[a if a != "assessment.json" else "malformed.json" for a in design_args],
        )
        design = call("design", *design_args)
        save(root / "design.json", design)
        preview_args = [
            "init",
            "plan",
            "--workspace",
            ".",
            "--destination",
            "center",
            "--assessment",
            "assessment.json",
            "--mapping",
            "mapping.json",
            "--design",
            "design.json",
        ]
        plan_report = call("init-plan", *preview_args)
        plan = plan_report["plan"]
        save(root / "plan.json", plan_report)
        expires = int(time.time()) + 3600
        sign(
            "approval.json",
            {
                "version": 1,
                "issuer": "fixture-owner",
                "operation": "init apply",
                "planSha256": plan["sha256"],
                "workspace": plan["workspace"],
                "workspaceId": plan["workspaceId"],
                "destination": plan["destination"],
                "inputs": plan["inputs"],
                "writeSet": plan["writeSet"],
                "expiresAt": expires,
                "documents": {
                    "assessment": "assessment.json",
                    "mapping": "mapping.json",
                    "design": "design.json",
                },
            },
        )
        apply = ["init", "apply", "--plan", "plan.json", "--approval", "approval.json"]
        mapping = (root / "mapping.json").read_bytes()
        (root / "mapping.json").write_bytes(mapping + b"\n")
        call("stale-plan", *apply)
        (root / "mapping.json").write_bytes(mapping)
        call(
            "init-interrupted",
            *apply,
            extra={"FACTORY_FIXTURE_INIT_INTERRUPT": "after-publish"},
        )
        center = root / "center"
        scope = ["--workspace", "center"]
        images["init-interrupted"] = snapshot(center)
        call("init-pending-status", *scope, "status")
        call("init-recover", "init", "recover", *apply[2:], "--run-id", plan["sha256"])
        images["init-recovered"] = snapshot(center)
        call("init-repeat", *apply)
        images["fresh-center"] = snapshot(center)
        call("doctor-clean", *scope, "doctor", "--offline")
        call("equip-missing-inventory", *scope, "equip", "plan", "--profile", "site-ts")
        save(
            center / "equip.site-ts.json",
            {
                "version": 1,
                "workspaceId": plan["workspaceId"],
                "discovery": "fixture-confirmed",
                "tools": {
                    name: {"state": "qualified", "version": "1.2.3"}
                    for name in ["git", "node", "npm", "code-scout"]
                },
            },
        )
        (center / "owner.txt").write_bytes(b"Owner notes\n")
        (center / "owner.txt").chmod(0o640)
        images["customized-before-equip"] = snapshot(center)
        equip = call("equip-plan", *scope, "equip", "plan", "--profile", "site-ts")
        save(root / "equip-plan.json", equip)
        ep = equip["plan"]
        claims = {
            "version": 1,
            "issuer": "fixture-owner",
            "reviewer": "fixture-reviewer",
            "operation": "equip apply",
            "planSha256": ep["sha256"],
            "workspace": ep["workspace"],
            "workspaceId": ep["workspaceId"],
            "expiresAt": expires,
            "writeSet": ep["proposedWrites"],
        }
        sign("equip-approval.json", claims, equip_key)
        equip_args = ["--plan", "equip-plan.json", "--approval", "equip-approval.json"]
        call(
            "equip-interrupted",
            *scope,
            "equip",
            "apply",
            *equip_args,
            extra={"FACTORY_FIXTURE_EQUIP_INTERRUPT": "before-publish"},
        )
        call("equip-pending-status", *scope, "status")
        call(
            "equip-recover",
            *scope,
            "equip",
            "recover",
            *equip_args,
            "--run-id",
            ep["sha256"],
        )
        images["equip-recovered"] = snapshot(center)
        call("equip-repeat", *scope, "equip", "apply", *equip_args)
        images["equipped-center"] = snapshot(center)
        call("status-clean", *scope, "status")
        save(
            root / "bundle.json",
            {
                "version": 1,
                "assessment": "assessment.json",
                "mapping": "mapping.json",
                "selection": "selection.json",
            },
        )
        call("update-plan", *scope, "update", "--plan", "--bundle", "bundle.json")
        selection = (root / "selection.json").read_bytes()
        save(
            root / "selection.json",
            {"version": 1, "repositories": [{"id": "web", "exclude": ["api"]}]},
        )
        call(
            "update-coverage-lost",
            *scope,
            "update",
            "--plan",
            "--bundle",
            "bundle.json",
        )
        (root / "selection.json").write_bytes(selection)
        call(
            "update-missing-bundle",
            *scope,
            "update",
            "--plan",
            "--bundle",
            "missing.json",
        )
        call("remove-plan", *scope, "remove", "factory-story", "--plan")
        call("rollback-missing-run", *scope, "rollback", "missing", "--plan")
        if qualify:
            from lifecycle import maintenance, restore_path

            cutover = maintenance(
                root,
                center,
                scope,
                call,
                sign,
                save,
                snapshot,
                images,
                expires,
                bool(python_factory),
                lambda: restore_path(root, copied, python_factory, env, snapshot),
            )
        (center / "FACTORY.md").write_text("Owner edit\n")
        call("status-customized", *scope, "status")
        images["customized-center"] = snapshot(center)
        claims.update(
            operation="equip reverse",
            writeSet=[{**row, "action": "delete"} for row in ep["proposedWrites"]],
        )
        sign("equip-approval.json", claims, equip_key)
        call(
            "equip-reverse",
            *scope,
            "equip",
            "reverse",
            *equip_args,
            "--run-id",
            ep["sha256"],
        )
        images["reversed-center"] = snapshot(center)
        images["repository-after"] = snapshot(root / "checkout")
        assert not (root / "executed").exists()
    output.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((distribution / "apps/cli/package.json").read_text())
    save(
        output / "runtime.json",
        {
            "package": manifest["name"],
            "version": manifest["version"],
            "node": subprocess.check_output(
                [str(node), "--version"], text=True
            ).strip(),
        },
    )
    if cutover:
        save(output / "cutover.json", cutover)
    for name, value in [("raw", raw), ("normalized", normalized), ("images", images)]:
        (output / f"{name}.json").write_text(json.dumps(value, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("distribution", type=Path)
    parser.add_argument("node", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--python-factory", type=Path)
    parser.add_argument("--qualify", action="store_true")
    args = parser.parse_args()
    os.umask(0o022)
    capture(
        args.distribution.resolve(),
        args.node.resolve(),
        args.output.resolve(),
        python_factory=args.python_factory,
        qualify=args.qualify,
    )
