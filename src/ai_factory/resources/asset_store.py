"""Read and verify the staged Factory asset set independently of the cwd."""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

from ..utils.scope import Boundaries, ScopeError, relative

ASSET_ROOT = Path(__file__).resolve().parents[1]
MANIFEST = "assets/manifest.json"
MANIFEST_SHA256 = "ec680241701fde6a7cd0288f9bc232ff7f9259da3d0bfc640a059f08a356d852"
ASSET_PATH = re.compile(
    r"assets/(?:skills|agents|prompts|templates|profiles|schemas|licenses|references)"
    r"/[a-z0-9][a-z0-9_-]*(?:/[a-zA-Z0-9_-]+)*(?:\.[a-z0-9_-]+)*\.[a-z]+"
)
MAX_BYTES = 128 * 1024
RELEASE_BLOCK = (
    "Redistribution rights unresolved for Factory-authored assets, including "
    "command-center-design. See MIGRATION.md."
)


class AssetError(ValueError):
    """A missing, unsafe or modified packaged asset."""

    def __init__(self, code: str, path: str):
        self.code = code
        self.path = path
        super().__init__(f"{code}: {path}")


def _read_file(root: Path, path: str) -> bytes:
    parts = relative(path)
    try:
        # The source asset reader canonicalizes its installation root.
        with Boundaries() as stack:
            parent = stack.descend(stack.open_workspace(root.resolve()), parts[:-1])
            return parent.read(parts[-1], MAX_BYTES, single_link=True)[0]
    except FileNotFoundError as exc:
        raise AssetError("missing-asset", path) from exc
    except ScopeError as exc:
        code = (
            "missing-asset"
            if exc.diagnostic["code"] == "missing-root"
            else "unsafe-asset"
        )
        raise AssetError(code, path) from exc
    except OSError as exc:
        raise AssetError("unreadable-asset", path) from exc


def verify_assets(root: Path = ASSET_ROOT) -> dict[str, bytes]:
    """Return verified asset bytes keyed by the original manifest paths.

    The staged manifest digest also detects missing or replaced pins.
    """
    raw = _read_file(root, MANIFEST)
    try:
        manifest = json.loads(raw)
        pins = manifest["assets"]["sha256ByPath"]
        if manifest["schemaVersion"] != 1 or not isinstance(pins, dict):
            raise ValueError("Invalid manifest")
    except (ValueError, KeyError, TypeError) as exc:
        raise AssetError("invalid-manifest", MANIFEST) from exc

    for path, digest in pins.items():
        if not ASSET_PATH.fullmatch(path) or path == MANIFEST:
            raise AssetError("unsafe-asset", path)
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise AssetError("invalid-pin", path)
    if hashlib.sha256(raw).hexdigest() != MANIFEST_SHA256:
        raise AssetError("manifest-digest-mismatch", MANIFEST)

    assets = {}
    for path, digest in pins.items():
        try:
            data = _read_file(root, path)
        except AssetError as exc:
            if exc.code == "missing-asset" and re.fullmatch(
                r"assets/skills/[^/]+/[^/]+/agents/openai[.]yaml", path
            ):
                continue
            raise
        if hashlib.sha256(data).hexdigest() != digest:
            raise AssetError("asset-digest-mismatch", path)
        assets[path] = data
    return assets


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify installed Factory assets.")
    parser.add_argument("--release-check", action="store_true")
    args = parser.parse_args()
    try:
        assets = verify_assets()
    except AssetError as exc:
        print(exc, file=sys.stderr)
        return 2
    if args.release_check:
        print(RELEASE_BLOCK, file=sys.stderr)
        return 2
    print(f"Verified {len(assets)} Factory assets.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
