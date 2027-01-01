"""Build published skill files without touching the destination."""

from ..resources.asset_store import verify_assets
from .equip_plan import LICENSE, catalog, closure

FILE_MODE = 0o644


def resolve_pack(pack):
    assets = verify_assets()
    rows = catalog(assets)
    seeds = [name for name, row in rows.items() if pack in ("all", row["pack"])]
    if not seeds:
        available = sorted({row["pack"] for row in rows.values()} | {"all"})
        raise ValueError(
            f"Unknown pack {pack}. Choose from {', '.join(available)}."
        )
    bundles = bundle_images(assets, rows, closure(rows, seeds))
    if not bundles:
        raise ValueError(f"Empty selection for pack {pack}")
    return bundles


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
