"""Inspect installed skill bundles without invoking a runtime or host tools."""

from ..utils.scope import Boundaries, ScopeError, digest, identity
from .skill_metadata import validate_skill_metadata


def discover_skills(workspace, expected_identity):
    """Return exact installed skill images bound to the selected center identity."""
    with Boundaries() as stack:
        center = stack.open_workspace(workspace, depth_limit=True)
        if identity(center.stat) != tuple(expected_identity):
            raise ScopeError("equip-discovery-scope", "Command Center changed.", 3)
        skills = stack.directory(center, "skills")
        packs = stack.descend(skills, ("assets", "skills"))
        entries = {}
        for pack in packs.list_names(128):
            bundles = stack.directory(packs, pack)
            for name in bundles.list_names(128):
                if name in entries:
                    raise ScopeError("skill-collision", f"Duplicate skill {name}.")
                bundle = stack.directory(bundles, name)
                raw, _ = bundle.read("SKILL.md", 128 * 1024, single_link=True)
                if "skill.json" in bundle.list_names(128):
                    metadata, _ = bundle.read(
                        "skill.json", 128 * 1024, single_link=True
                    )
                    validate_skill_metadata(metadata, pack=pack, name=name)
                entries[name] = digest(raw)
        skills.check()
        dev, ino = identity(skills.stat)
        return dict(dev=str(dev), ino=str(ino), skills=entries)
