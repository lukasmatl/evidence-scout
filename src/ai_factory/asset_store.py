"""Compatibility imports and executable shim for the resource verifier."""

import sys

from .resources.asset_store import (
    ASSET_PATH,
    ASSET_ROOT,
    MANIFEST,
    MANIFEST_SHA256,
    MAX_BYTES,
    RELEASE_BLOCK,
    AssetError,
    main,
    verify_assets,
)

__all__ = [
    "ASSET_PATH",
    "ASSET_ROOT",
    "MANIFEST",
    "MANIFEST_SHA256",
    "MAX_BYTES",
    "RELEASE_BLOCK",
    "AssetError",
    "main",
    "verify_assets",
]


if __name__ == "__main__":
    sys.exit(main())
