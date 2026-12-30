"""Install verified skill bundles in an agent discovery directory."""

from pathlib import Path
from shutil import rmtree
from tempfile import TemporaryDirectory

from ..resources.asset_store import AssetError, verify_assets
from ..utils.diagnostics import diagnostic
from .equip_plan import LICENSE, catalog, closure


def install_skills(options):
    root = Path(options["workspace"]) if "workspace" in options else Path.home()
    destination = root / ".agents" / "skills"
    created = []
    try:
        if not root.is_dir():
            raise ValueError(f"Missing workspace: {root}")
        for folder in (destination.parent, destination):
            if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
                raise ValueError(f"Expected a real directory: {folder}")

        assets = verify_assets()
        rows = catalog(assets)
        pack = options["pack"]
        seeds = [name for name, row in rows.items() if pack in ("all", row["pack"])]
        if not seeds:
            available = sorted({row["pack"] for row in rows.values()} | {"all"})
            raise ValueError(
                f"Unknown pack {pack}. Choose from {', '.join(available)}."
            )
        bundles = bundle_images(assets, rows, closure(rows, seeds))
        pending = []
        for name, files in bundles.items():
            target = destination / name
            if target.is_symlink():
                raise ValueError(f"Existing symlink: {target}")
            if not target.exists():
                pending.append(name)
                continue
            if (
                not target.is_dir()
                or any(
                    path.is_symlink()
                    or (
                        path.is_file()
                        and not (
                            path.relative_to(target) == Path("agents/openai.yaml")
                            and "agents/openai.yaml" not in files
                        )
                        and files.get(str(path.relative_to(target)))
                        != path.read_bytes()
                    )
                    for path in target.rglob("*")
                )
                or any(not (target / path).is_file() for path in files)
            ):
                raise ValueError(f"Existing skill differs: {target}")

        if options.get("scope") == "project" and not options.get("dry-run"):
            from scout_core.storage import initialize_workspace_directory

            initialize_workspace_directory("factory", root)
        if pending and not options.get("dry-run"):
            destination.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(dir=destination) as staging:
                for name in pending:
                    bundle = Path(staging) / name
                    for relative, content in bundles[name].items():
                        path = bundle / relative
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_bytes(content)
                for name in pending:
                    target = destination / name
                    if target.exists() or target.is_symlink():
                        raise FileExistsError(str(target))
                    (Path(staging) / name).rename(target)
                    created.append(target)
        return [], dict(
            destination=str(destination),
            skills=pending,
            bundleNames=list(bundles),
            dryRun=bool(options.get("dry-run")),
        )
    except (OSError, ValueError, AssetError) as error:
        for path in created:
            rmtree(path)
        return [diagnostic("skill-install-failed", str(error))], None


def bundle_images(assets, rows, names):
    bundles = {}
    for name in names:
        row = rows[name]
        prefix = row["path"].removesuffix("SKILL.md")
        bundles[name] = {
            path.removeprefix(prefix): content
            for path, content in assets.items()
            if path.startswith(prefix)
        }

        files = bundles[name]
        for notice in row["notices"]:
            relative = (
                "LICENSE.txt"
                if notice == LICENSE
                else notice.removeprefix("assets/")
            )
            files[relative] = assets[notice]
        for resource in row["resources"]:
            if resource.startswith("assets/"):
                files[resource.removeprefix("assets/")] = assets[resource]
        if row["resources"]:
            files["SKILL.md"] = files["SKILL.md"].replace(
                b"../../../references/", b"references/"
            )
            helpers = "references/skill-helpers.md"
            if helpers in files:
                files[helpers] = (
                    files[helpers]
                    .replace(
                        b"../skills/engineering/factory-tickets/LICENSE.txt",
                        b"../LICENSE.txt",
                    )
                    .replace(
                        b"../skills/engineering/factory-verify/LICENSE.txt",
                        b"../LICENSE.txt",
                    )
                )

    return bundles
