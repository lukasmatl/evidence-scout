"""Project engineering skills for setup."""

from pathlib import Path


def project_skills(
    workspace: Path, *, install: bool = False
) -> tuple[tuple[str, ...], Path]:
    """Preview verified bundles by default, or explicitly install them."""
    from ai_factory.equip.install_skills import install_skills

    diagnostics, result = install_skills(
        {
            "workspace": workspace.resolve(),
            "pack": "engineering",
            "dry-run": not install,
        }
    )
    if diagnostics:
        raise ValueError("\n".join(f"{d['code']}: {d['message']}" for d in diagnostics))
    return tuple(result["bundleNames"]), Path(result["destination"])
