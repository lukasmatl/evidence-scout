import json
from hashlib import sha256
from pathlib import Path
from stat import S_ISDIR, S_ISREG

from ..resources.asset_store import AssetError, verify_assets
from ..utils.diagnostics import diagnostic
from ..utils.scope import Boundaries, ScopeError
from .equip_plan import catalog
from .pack_images import bundle_images
from .skill_metadata import validate_skill_metadata


def matches(stack, bundle, files):
    for path, expected in files.items():
        parts = Path(path).parts
        parent = stack.descend(bundle, parts[:-1])
        actual, _ = parent.read(parts[-1], len(expected) + 1, single_link=True)
        if actual != expected:
            return False
    return True


def scan(stack, root, scope, images, catalog_rows, shadowed, *, documents_only=False):
    directory = stack.open_workspace(root)
    for part in (".agents", "skills"):
        if directory.entry(part) is None:
            return
        directory = stack.directory(directory, part)
    for name in sorted(directory.list_names(1024)):
        row = dict(
            id=name,
            scope=scope,
            origin=str(directory.path / name),
            version=None,
            managed=False,
            shadowed=name in shadowed,
            compatible=False,
            reusable=False,
        )
        try:
            if not S_ISDIR(directory.entry(name).st_mode):
                if not documents_only:
                    yield row
                continue
            bundle = stack.directory(directory, name)
            names = bundle.list_names(512)
            if "SKILL.md" not in names or not S_ISREG(bundle.entry("SKILL.md").st_mode):
                if not documents_only:
                    yield row
                continue
            if documents_only:
                yield row
                continue
            document, _ = bundle.read("SKILL.md", 128 * 1024, single_link=True)
            files = images.get(name)
            if "skill.json" in names:
                raw, _ = bundle.read("skill.json", 128 * 1024, single_link=True)

                row["integrity"] = {
                    "SKILL.md": sha256(document).hexdigest(),
                    "skill.json": sha256(raw).hexdigest(),
                }
                data = json.loads(raw)
                pack = catalog_rows[name]["pack"] if files else data.get("pack")
                metadata = validate_skill_metadata(raw, pack=pack, name=name)
                row["version"] = metadata["version"]
                row["metadata"] = metadata
                if files:
                    if "skill.json" not in files or not matches(stack, bundle, files):
                        row["error"] = (
                            "Catalog ID collision or bundle integrity mismatch"
                        )
                        yield row
                        continue
                    version = catalog_rows[name]["provenance"].get("version")
                    if "skill.json" in files:
                        expected = validate_skill_metadata(
                            files["skill.json"], pack=pack, name=name
                        )
                        version = expected["version"]
                        if scope not in expected["installation"]["scopes"]:
                            version = None
                    row["compatible"] = (
                        version == metadata["version"]
                        and scope in metadata["installation"]["scopes"]
                    )
            elif files and "skill.json" not in files:
                row["compatible"] = matches(stack, bundle, files)
                if row["compatible"]:
                    row["version"] = catalog_rows[name]["provenance"].get("version")
            row["reusable"] = (
                scope == "global" and row["compatible"] and not row["shadowed"]
            )
        except (ScopeError, ValueError, RecursionError, AttributeError) as error:
            row["error"] = str(error)
        yield row


def scan_project(stack, workspace, images=None, rows=None):
    return scan(
        stack, workspace, "project", images, rows, set(), documents_only=images is None
    )


def inspect_skills(workspace):
    try:
        assets = verify_assets()
        rows = catalog(assets)
        images = bundle_images(assets, rows, rows)
        with Boundaries() as stack:
            project = list(scan_project(stack, workspace, images, rows))
            ids = {item["id"] for item in project}
            return [], project + list(
                scan(stack, Path.home(), "global", images, rows, ids)
            )
    except ScopeError as error:
        return [error.diagnostic], []
    except (AssetError, OSError, KeyError) as error:
        return [diagnostic("equip-inspect", str(error), 2)], []
