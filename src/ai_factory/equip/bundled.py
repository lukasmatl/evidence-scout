from ..resources.asset_store import AssetError, verify_assets
from ..utils.diagnostics import diagnostic
from ..utils.scope import ScopeError
from .equip_plan import catalog
from .skill_metadata import validate_skill_metadata


def bundled_catalog():
    try:
        assets = verify_assets()
        skills = []
        for name, row in sorted(catalog(assets).items()):
            path = row["path"].removesuffix("SKILL.md") + "skill.json"
            metadata = None
            if path in assets:
                if len(assets[path]) > 128 * 1024:
                    raise ScopeError("skill-metadata", f"{path} exceeds 128 KiB")
                metadata = validate_skill_metadata(
                    assets[path], pack=row["pack"], name=name
                )
            skills.append({"id": name, "pack": row["pack"], "metadata": metadata})
        return [], skills
    except ScopeError as error:
        return [error.diagnostic], []
    except (AssetError, KeyError, TypeError) as error:
        return [diagnostic("invalid-equip-catalog", str(error), 2)], []
