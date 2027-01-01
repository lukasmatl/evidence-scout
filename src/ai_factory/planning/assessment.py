"""Bounded static assessment of explicitly selected repository roots."""

import json
import os
import re
import stat
import subprocess
from pathlib import Path

from scout_core.storage import components, storage_path

from ..skills.tool_prerequisites import run_tool
from ..utils.diagnostics import diagnostic
from ..utils.scope import Boundaries, ScopeError, digest, identity, pruned, roots
from .signals import REVIEW_SCRIPTS, normalize

ROOT_SIGNALS = {
    "tsconfig.json": (
        "typescript-config",
        "Review the compiler settings for the first check.",
    ),
    "global.json": ("dotnet-sdk-config", "Review the SDK pin before choosing a check."),
    **{
        name: ("dependency-lock", "Review the lockfile and approve dependency setup.")
        for name in ("yarn.lock", "package-lock.json", "pnpm-lock.yaml")
    },
    **{
        name: ("runtime-config", "Confirm the declared Node runtime is available.")
        for name in (".node-version", ".nvmrc")
    },
    "AGENTS.md": ("instructions", "Review repository instructions before onboarding."),
    "FACTORY.md": ("instructions", "Review existing Factory guidance."),
    "README.md": ("instructions", "Review documented setup and check prerequisites."),
    "Makefile": (
        "script-source",
        "Review check targets and prerequisites before running them.",
    ),
    **{
        name: ("ci-definition", "Review CI check definitions and prerequisites.")
        for name in (".gitlab-ci.yml", "azure-pipelines.yml")
    },
}
PATTERNS = {
    "api": re.compile(
        r"(?:\bexpect\s*\([^\n]*(?:status|body|json)[^\n]*\)\s*\.|\.expect\s*\(\s*[1-5][0-9]{2}\b|\bAssert\.\w+\([^\n]*StatusCode)"
    ),
    "browser": re.compile(
        r"\bexpect\s*\(\s*(?:page|locator|screen)\b[^\n]*\)\s*\.(?:toBeVisible|toHaveFocus|toHaveURL|toHaveText)\b"
    ),
}
LIMIT = 128 * 1024


def finding(
    source,
    code,
    fix,
    unknown,
    *,
    confidence="high",
    action="first-check",
    priority=2,
    **extra,
):
    return dict(
        sourcePath=source,
        code=code,
        confidence=confidence,
        affectedAction=action,
        recommendedFix=fix,
        unknowns=[unknown],
        priority=priority,
        **extra,
    )


class Inspection:
    def __init__(self, stack, root, exclusions):
        self.stack = stack
        self.root = root
        self.exclusions = exclusions
        self.findings = []

    def add(self, *args, **kwargs):
        self.findings.append(finding(*args, **kwargs))

    def read(self, parent, name, source):
        info = parent.entry(name)
        if info is None:
            return None
        limit = 8 * 1024 * 1024 if source == "package-lock.json" else LIMIT
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > limit:
            self.add(
                source,
                "unreadable-signal",
                "Review the evidence file in the approved checkout.",
                f"File exceeds {limit} bytes."
                if info.st_size > limit
                else "File is linked or nonregular.",
                confidence="unknown",
                priority=1,
            )
            return None
        data, actual = parent.read(name, limit, single_link=True)
        if identity(actual) != identity(info) or actual.st_mtime_ns != info.st_mtime_ns:
            raise ScopeError(
                "boundary-changed", "An evidence file changed during assessment.", 3
            )
        return data

    def directory(self, path, *, internal=False):
        if pruned(path, self.exclusions, internal=internal):
            return None
        parent = self.root
        for index, name in enumerate(path):
            info = parent.entry(name)
            if info is None:
                return None
            if not stat.S_ISDIR(info.st_mode):
                self.add(
                    "/".join(path[: index + 1]),
                    "unreadable-signal",
                    "Review the evidence directory.",
                    "Evidence coverage is unknown.",
                    confidence="unknown",
                    priority=1,
                )
                return None
            parent = self.stack.directory(parent, name)
            if parent.entry(".git") is not None:
                return None
        return parent

    def names(self, parent, suffixes, prefix=()):
        names = [
            name
            for name in parent.list_names()
            if name.endswith(suffixes) and not pruned((*prefix, name), self.exclusions)
        ]
        if len(names) > 24:
            raise ScopeError(
                "inspection-limit", "The evidence file count limit was exceeded.", 3
            )
        return names

    def package(self, data):
        self.add(
            "package.json",
            "package-manifest",
            "Review dependency and package manager declarations.",
            "Dependency installation and test outcomes are unknown.",
            sha256=digest(data),
        )
        try:
            manifest = json.loads(data.decode("utf-8"), parse_constant=reject_constant)
            scripts = manifest.get("scripts", {})
            if not isinstance(scripts, dict) or any(
                not isinstance(value, str) for value in scripts.values()
            ):
                raise ValueError
        except (ValueError, AttributeError, RecursionError):
            self.add(
                "package.json",
                "invalid-manifest",
                "Provide valid package metadata and script definitions.",
                "Available package checks are unknown.",
                priority=0,
            )
            return False

        for script, signal in REVIEW_SCRIPTS.items():
            if scripts.get(script, "").strip():
                self.add(
                    "package.json",
                    f"{signal}-script-declared",
                    f"Review scripts.{script} and its prerequisites.",
                    "Script behavior and results are unverified.",
                )
        checks = False
        for name in ("typecheck", "lint", "test", "start", "dev"):
            if name in scripts and not scripts[name].strip():
                self.add(
                    "package.json",
                    f"{name}-script-empty",
                    "Review the empty script declaration.",
                    "No command is defined for this script.",
                )
            elif name in scripts:
                checks |= name not in ("start", "dev")
                self.add(
                    "package.json",
                    f"{name}-script-declared",
                    "Review the declared script, lifecycle hooks and prerequisites.",
                    "Script behavior and check outcome are unverified.",
                    priority=1,
                )
        return checks

    def examples(self):
        for path in (
            (),
            ("test",),
            ("tests",),
            ("e2e",),
            ("tests", "api"),
            ("tests", "browser"),
            ("tests", "e2e"),
        ):
            parent = self.directory(path)
            if parent is None:
                continue
            for name in self.names(
                parent,
                (".test.ts", ".spec.ts", ".test.js", ".spec.js", "Tests.cs"),
                path,
            ):
                source = "/".join((*path, name))
                data = self.read(parent, name, source)
                if data is None:
                    continue
                content = data.decode("latin1")
                for kind, pattern in PATTERNS.items():
                    match = pattern.search(content)
                    if match:
                        self.add(
                            source,
                            f"{kind}-assertion",
                            "Review the cited assertion for reuse.",
                            "Static assertion signal. Execution and readiness "
                            "are unverified.",
                            confidence="medium",
                            action="design",
                            line=content.count("\n", 0, match.start()) + 1,
                            sha256=digest(data),
                        )

    def owner_intent(self, filename="intent.json", folder=None):
        if folder is None:
            folder = str(
                storage_path("factory", workspace=self.root.path).relative_to(
                    self.root.path
                )
            )
        path = f"{folder}/{filename}"
        if pruned((*Path(folder).parts, filename), self.exclusions, internal=True):
            return None
        parent = self.directory(Path(folder).parts, internal=True)
        if parent:
            data = self.read(parent, filename, path)
            if data is not None:
                try:
                    return json.loads(
                        data.decode("utf-8"), parse_constant=reject_constant
                    )
                except (ValueError, RecursionError):
                    self.add(
                        path,
                        "invalid-intent",
                        "Review owner intent.",
                        "Owner preferences are unknown.",
                        confidence="unknown",
                    )
        return None

    def inspect(self):
        checks = False
        if not pruned(("package.json",), self.exclusions):
            data = self.read(self.root, "package.json", "package.json")
            if data is not None:
                checks = self.package(data)
        for name, (code, fix) in ROOT_SIGNALS.items():
            if not pruned((name,), self.exclusions):
                data = self.read(self.root, name, name)
                if data is not None:
                    if name == "package-lock.json":
                        try:
                            lock = json.loads(data, parse_constant=reject_constant)
                            if not isinstance(lock, dict):
                                raise ValueError
                        except (ValueError, RecursionError):
                            self.add(
                                name,
                                "unreadable-signal",
                                "Review package-lock.json.",
                                "Malformed npm lockfile JSON.",
                                confidence="unknown",
                                priority=1,
                                sha256=digest(data),
                            )
                            continue
                    self.add(
                        name,
                        code,
                        fix,
                        "Configuration applicability and check results are unverified.",
                        sha256=digest(data),
                    )
        for index, name in enumerate(
            self.names(self.root, (".csproj", ".fsproj", ".sln", ".slnx")), 1
        ):
            source = f"<dotnet-project-{index}>"
            if self.read(self.root, name, source) is not None:
                self.add(
                    source,
                    "dotnet-project",
                    "Review the project and confirm the SDK and restored dependencies.",
                    "SDK availability and build results are unverified.",
                    priority=1,
                )
        self.examples()
        scripts = self.directory(("scripts",))
        if scripts:
            for name in ("check.sh", "test.sh"):
                source = f"scripts/{name}"
                if (
                    not pruned(("scripts", name), self.exclusions)
                    and self.read(scripts, name, source) is not None
                ):
                    self.add(
                        source,
                        "script-source",
                        "Review the script and confirm its prerequisites.",
                        "Script behavior and check outcome are unverified.",
                    )
        path = (".github", "workflows")
        workflows = self.directory(path)
        if workflows:
            for index, name in enumerate(
                self.names(workflows, (".yml", ".yaml"), path), 1
            ):
                label = (
                    name
                    if re.fullmatch(r"(ci|test)\.ya?ml", name)
                    else f"<workflow-{index}>"
                )
                source = f".github/workflows/{label}"
                if self.read(workflows, name, source) is not None:
                    self.add(
                        source,
                        "ci-definition",
                        "Review CI check definitions and prerequisites.",
                        "Workflow commands and results are unverified.",
                    )
        if not checks:
            self.add(
                ".",
                "first-check-unresolved",
                "Identify the first supported check and confirm its prerequisites.",
                "No first check was established from the inspected signals.",
                confidence="medium",
                priority=0,
            )
        self.add(
            ".git",
            "git-state-unknown",
            "Review checkout state before planning changes.",
            "Dirty state was not probed.",
            confidence="unknown",
            action="onboard",
        )
        return sorted(self.findings, key=lambda item: item["priority"])


def reject_constant(value):
    raise ValueError(value)


def scout_status(stack, root):
    """Use only the public status probe, without initializing or scanning."""
    directory = root
    for component in components("code-scout"):
        state = directory.entry(component)
        if state is None:
            break
        if not stat.S_ISDIR(state.st_mode):
            return None, "Scout state contains an unsafe path."
        directory = stack.directory(directory, component)
    else:
        for name in (
            "config.yaml",
            "code-scout.db",
            "code-scout.db-wal",
            "code-scout.db-shm",
        ):
            info = directory.entry(name)
            if info is not None and (
                not stat.S_ISREG(info.st_mode)
                or info.st_nlink != 1
                or name.endswith(("-wal", "-shm"))
            ):
                return None, "Scout state contains an unsafe path or active journal."
    try:
        result = run_tool(
            ["code-scout", "status", "--workspace", str(root.path), "--format", "json"],
            cwd=root.path,
            timeout=60,
            env={
                **os.environ,
                "PYTHONDONTWRITEBYTECODE": "1",
                "GIT_OPTIONAL_LOCKS": "0",
            },
        )
        if result.returncode:
            raise ValueError
        report = json.loads(result.stdout)
        evidence = dict(
            index=report["index"]["state"],
            freshness=report["freshness"]["state"],
            scanScope=report["coverage"]["scan_scope"]["state"],
            files=report["coverage"]["file_discovery"]["file_count"],
        )
        if (
            report["schema_version"] != "1"
            or any(
                not isinstance(evidence[key], str)
                for key in ("index", "freshness", "scanScope")
            )
            or type(evidence["files"]) is not int
        ):
            raise ValueError
    except FileNotFoundError:
        return None, "Code Scout is unavailable on PATH."
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return None, "Code Scout status failed."
    root.check()
    if (
        evidence["index"] == "ready"
        and evidence["freshness"] == "fresh"
        and evidence["scanScope"] == "full"
        and evidence["files"] > 0
    ):
        return evidence, None
    return evidence, "Scout did not establish fresh full-scan file coverage."


def assess(values):
    from scout_core.config import ConfigError, resolve_config

    diagnostics = []
    repositories = []
    reason = None
    try:
        settings = resolve_config(
            "factory",
            {"exclude": []},
            workspace=Path(values.get("workspace") or "."),
            flags={"exclude": values["exclude"]} if "exclude" in values else {},
        )
        with Boundaries() as stack:
            selected = roots(
                stack,
                values.get("workspace"),
                values.get("repo"),
                settings.values["exclude"],
            )
            for index, selection in enumerate(selected, 1):
                root = selection.root
                exclusions = selection.exclusions
                with Boundaries() as inspection_stack:
                    inspection = Inspection(inspection_stack, root, exclusions)
                    intent = inspection.owner_intent()
                    findings = inspection.inspect()
                repo = dict(
                    id=f"repo-{index}",
                    findings=findings,
                    signals=normalize(f"repo-{index}", findings, intent),
                    execution="disabled",
                    verification="unverified",
                    scope=dict(
                        pathBinding=selection.binding,
                        directory=list(identity(root.stat)),
                        exclusions=sorted(
                            {"/".join(parts) or "." for parts in exclusions}
                        ),
                    ),
                )
                repositories.append(repo)
                if str(root.path) == os.path.abspath(values.get("workspace", ".")):
                    if values.get("repo") is None and not exclusions:
                        evidence, reason = scout_status(stack, root)
                        if evidence is not None:
                            repo["scout"] = evidence
    except ConfigError as error:
        diagnostics.append(diagnostic("invalid-config", str(error), 2))
    except ScopeError as error:
        diagnostics.append(error.diagnostic)
    except OSError:
        diagnostics.append(
            diagnostic(
                "inspection-incomplete",
                "A filesystem boundary or evidence file could not be inspected.",
                3,
            )
        )
    if any(
        item["code"] == "unreadable-signal"
        for repo in repositories
        for item in repo["findings"]
    ):
        diagnostics.append(
            diagnostic(
                "inspection-incomplete",
                "One or more evidence paths could not be inspected.",
                3,
            )
        )
    available = (
        bool(repositories)
        and all("scout" in repo for repo in repositories)
        and reason is None
    )
    if repositories and not available:
        diagnostics.append(
            diagnostic(
                "scout-coverage-unavailable",
                f"{reason or 'No qualified Scout evidence is available.'} "
                "Coverage is limited to bounded file inspection.",
                1,
            )
        )
    return diagnostics, dict(
        repositories=repositories,
        scoutCoverage="available"
        if available
        else "unavailable"
        if repositories
        else "not-assessed",
        execution="disabled",
    )
