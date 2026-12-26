"""Preview resolved project bundles against descriptor-bound targets."""

from pathlib import PurePosixPath

from ..planning.assessment import Inspection, normalize
from ..planning.design import reject
from ..utils.scope import digest, identity, path_binding
from ..utils.serialization import encode
from .equip_plan import CATALOG, catalog
from .install_skills import bundle_images
from .resolve import resolve_skills


def preview(root, stack, assets):
    errors, report = resolve_skills(
        {"workspace": str(root.path), "from-selection": True}, planning=True
    )
    if errors:
        error = errors[0]
        reject(error["code"], error["message"], error["exitCode"])
    selection = report["selection"]
    resolution = report["resolution"]
    names = sorted(set(resolution["skills"]) - set(resolution["reused"]))
    if not names or selection["settings"]["scope"] != "project":
        reject("invalid-selection", "Select new project skills.", 2)
    bundles = bundle_images(assets, catalog(assets), names)
    directories = []
    parent = root
    for name, path in [(".agents", "."), ("skills", "skills")]:
        if parent and parent.entry(name) is not None:
            parent = stack.directory(parent, name)
            directories.append(
                dict(action="retain", path=path, identity=list(identity(parent.stat)))
            )
        else:
            parent = None
            directories.append(dict(action="mkdir", path=path, mode=0o755))
    contents = {}
    folders = set()
    for name, files in bundles.items():
        if parent and parent.entry(name) is not None:
            reject("occupied-skill", "Existing skill directory.", 2)
        for relative, data in files.items():
            path = PurePosixPath("skills", name, relative)
            contents[str(path)] = data
            folders.update(
                str(p) for p in path.parents if str(p) not in (".", "skills")
            )
    directories.extend(
        dict(action="mkdir", path=p, mode=0o755) for p in sorted(folders)
    )
    writes = [
        dict(action="create", path=".agents/" + p, sha256=digest(data), mode=0o644)
        for p, data in sorted(contents.items())
    ]
    inspection = Inspection(stack, root, [])
    signals = normalize("repo-1", inspection.inspect(), inspection.owner_intent())
    plan = dict(
        assessmentSha256=digest(encode(signals)),
        version=1,
        workspace=dict(
            pathSha256=path_binding(root.path), directory=list(identity(root.stat))
        ),
        workspaceId=selection["workspaceId"],
        **report,
        selectionSha256=digest(encode(selection)),
        closure=dict(
            catalogSha256=digest(assets[CATALOG]), skills=[dict(id=n) for n in names]
        ),
        directories=directories,
        proposedWrites=writes,
        profile="selection",
        roles=[],
        tools=[],
        blockers=[],
    )
    return dict(plan, sha256=digest(encode(plan))), contents
