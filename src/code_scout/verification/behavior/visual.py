"""Offline screenshot and layout evidence for a reviewed process gate."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import platform
import re
import sys
from pathlib import Path

from code_scout.verification.behavior.browser import _invalid, observe_browser
from code_scout.verification.behavior.comparison import InvalidObservation, parse_json

METRIC = "changed-pixel-ppm"
_LIMIT = 4 * 1024 * 1024
_PIXEL_LIMIT = 1_000_000


def _read(path):
    with path.open("rb") as stream:
        data = stream.read(_LIMIT + 1)
    if not data or len(data) > _LIMIT:
        raise _invalid(f"Missing or oversized evidence: {path.name}")
    return data


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _integer(value, minimum, maximum):
    return type(value) is int and minimum <= value <= maximum


def _settings(config):
    if not isinstance(config, dict) or config.keys() != {
        "metric",
        "max_changed_ppm",
        "max_layout_px",
        "masks",
        "baseline",
    }:
        raise _invalid("Invalid visual settings")
    if (
        config["metric"] != METRIC
        or not _integer(config["max_changed_ppm"], 0, _PIXEL_LIMIT)
        or not _integer(config["max_layout_px"], 0, 1000)
        or not isinstance(config["masks"], dict)
        or not isinstance(config["baseline"], dict)
    ):
        raise _invalid("Invalid metric, tolerances or masks")


def _layout(page, checkpoint):
    result = {}
    for selector in checkpoint["selectors"]:
        boxes = [node.bounding_box() for node in page.locator(selector).all()]
        if not boxes or any(box is None for box in boxes):
            raise _invalid(f"Missing layout evidence for {selector}")
        result[selector] = boxes
    return result


def _distance(baseline, observed):
    if baseline.keys() != observed.keys():
        raise _invalid("Layout selectors differ")
    if any(len(boxes) != len(baseline[key]) for key, boxes in observed.items()):
        return None
    return max(
        abs(box[axis] - old[axis])
        for key, boxes in observed.items()
        for box, old in zip(boxes, baseline[key], strict=True)
        for axis in ("x", "y", "width", "height")
    )


def _artifact(directory, name, data):
    with (directory / name).open("xb") as stream:
        stream.write(data)
    return {"name": name, "sha256": _sha(data), "size_bytes": len(data)}


def _encode(data):
    return base64.b64encode(data).decode("ascii")


def _compare_pixels(page, baseline, observed, masks):
    if (
        not isinstance(masks, list)
        or len(masks) > 20
        or any(
            not isinstance(mask, list)
            or len(mask) != 4
            or not all(_integer(v, 0, 1280) for v in mask)
            or not mask[2]
            or not mask[3]
            or mask[0] + mask[2] > 1280
            or mask[1] + mask[3] > 800
            for mask in masks
        )
    ):
        raise _invalid("Invalid mask rectangle")
    # Use Chromium's PNG codec in a blank page, isolated from the fixture.
    codec = page.context.new_page()
    try:
        result = codec.evaluate(
            """async ([before, after, masks]) => {
            async function decode(data) {
                const image = new Image();
                image.src = 'data:image/png;base64,' + data;
                await image.decode();
                return image;
            }
            const [a, b] = await Promise.all([decode(before), decode(after)]);
            const {width, height} = b;
            if (width !== 1280 || height !== 800 ||
                a.width !== width || a.height !== height) return null;
            const canvas = document.createElement('canvas');
            canvas.width = width;
            canvas.height = height;
            const ctx = canvas.getContext('2d', {willReadFrequently: true});
            ctx.drawImage(a, 0, 0);
            const left = ctx.getImageData(0, 0, width, height).data;
            ctx.clearRect(0, 0, width, height);
            ctx.drawImage(b, 0, 0);
            const right = ctx.getImageData(0, 0, width, height).data;
            const diff = ctx.createImageData(width, height);
            let changed = 0, compared = 0;
            for (let y = 0; y < height; y++) {
                for (let x = 0; x < width; x++) {
                    if (masks.some(([mx, my, w, h]) =>
                        x >= mx && x < mx + w && y >= my && y < my + h)) continue;
                    compared++;
                    const i = 4 * (y * width + x);
                    const differs = left[i] !== right[i] ||
                        left[i+1] !== right[i+1] || left[i+2] !== right[i+2] ||
                        left[i+3] !== right[i+3];
                    if (differs) changed++;
                    diff.data[i] = differs ? 255 : 0;
                    diff.data[i+3] = 255;
                }
            }
            ctx.putImageData(diff, 0, 0);
            return {changed, compared, diff: canvas.toDataURL().split(',')[1]};
        }""",
            [_encode(baseline), _encode(observed), masks],
        )
    finally:
        codec.close()
    if not result or not result["compared"]:
        raise _invalid("Mismatched dimensions or fully masked screenshot")
    return result


def run_visual(*, workflow, html, output, reviewed=None, reviewed_sha256=None):
    """Capture a baseline proposal or compare against a digest-pinned review."""
    config = None
    images = {}
    if reviewed is not None:
        raw = _read(reviewed)
        if _sha(raw) != reviewed_sha256:
            raise _invalid("Reviewed visual settings digest mismatch")
        parse_json(raw, max_json_bytes=_LIMIT, side="reviewed visual settings")
        config = json.loads(raw)
        _settings(config)
        baseline = config["baseline"]
        if baseline["workflow_sha256"] != _sha(workflow):
            raise _invalid("Reviewed workflow digest mismatch")
        if not isinstance(baseline["checkpoints"], dict) or (
            baseline["checkpoints"].keys() != config["masks"].keys()
        ):
            raise _invalid("Invalid reviewed checkpoint coverage")
        for name, check in baseline["checkpoints"].items():
            if not re.fullmatch(r"[a-z][a-z0-9-]{0,39}", name):
                raise _invalid("Invalid reviewed checkpoint ID")
            try:
                image = _read(reviewed.parent / f"{name}.png")
            except FileNotFoundError as error:
                raise _invalid(f"Missing baseline screenshot: {name}") from error
            if image[:24] != (
                b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR"
                + (1280).to_bytes(4, "big")
                + (800).to_bytes(4, "big")
            ):
                raise _invalid(f"Invalid baseline PNG dimensions: {name}")
            if _sha(image) != check["image"]["sha256"]:
                raise _invalid(f"Baseline screenshot digest mismatch: {name}")
            images[name] = image

    output.mkdir()
    checkpoints = {}

    def capture(page, checkpoint):
        name = checkpoint["id"]
        layout = _layout(page, checkpoint)
        screenshot = page.screenshot(animations="disabled", caret="hide", scale="css")
        if len(screenshot) > _LIMIT:
            raise _invalid("Oversized screenshot")
        result = {"layout": layout}
        if config is not None:
            baseline = config["baseline"]["checkpoints"].get(name)
            if baseline is None or name not in config["masks"]:
                raise _invalid(f"Missing checkpoint evidence: {name}")
            before = images[name]
            pixels = _compare_pixels(page, before, screenshot, config["masks"][name])
            distance = _distance(baseline["layout"], layout)
            result.update(
                changed_pixels=pixels["changed"],
                compared_pixels=pixels["compared"],
                max_layout_delta_px=distance,
                baseline_layout=baseline["layout"],
                passed=(
                    pixels["changed"] * _PIXEL_LIMIT
                    <= config["max_changed_ppm"] * pixels["compared"]
                    and distance is not None
                    and distance <= config["max_layout_px"]
                ),
                baseline=_artifact(output, f"{name}-baseline.png", before),
                diff=_artifact(
                    output, f"{name}-diff.png", base64.b64decode(pixels["diff"])
                ),
            )
        result["image"] = _artifact(output, f"{name}.png", screenshot)
        checkpoints[name] = result

    observed = json.loads(
        observe_browser(workflow=workflow, html=html, capture=capture)
    )
    environment = {
        **observed["observer"],
        "platform": platform.platform(),
        "font": "chromium-monospace-v1",
        "animations": "disabled",
    }
    report = {
        "environment": environment,
        "workflow_sha256": observed["workflow_sha256"],
        "checkpoints": checkpoints,
    }
    if config is not None:
        baseline = config["baseline"]
        if (
            baseline["environment"] != environment
            or baseline["workflow_sha256"] != report["workflow_sha256"]
            or baseline["checkpoints"].keys() != checkpoints.keys()
            or config["masks"].keys() != checkpoints.keys()
        ):
            raise _invalid(
                "Visual environments, workflows or checkpoint coverage differ"
            )
        report.update(
            reviewed_sha256=reviewed_sha256,
            metric=config["metric"],
            max_changed_ppm=config["max_changed_ppm"],
            max_layout_px=config["max_layout_px"],
            masks=config["masks"],
            passed=all(check["passed"] for check in checkpoints.values()),
        )
    _artifact(output, "report.json", json.dumps(report, indent=2).encode())
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workflow", required=True, type=Path)
    parser.add_argument("--html", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--reviewed", type=Path)
    parser.add_argument("--reviewed-sha256")
    args = parser.parse_args()
    if bool(args.reviewed) != bool(args.reviewed_sha256):
        parser.error("--reviewed and --reviewed-sha256 are required together")
    try:
        report = run_visual(
            workflow=_read(args.workflow),
            html=_read(args.html),
            output=args.output,
            reviewed=args.reviewed,
            reviewed_sha256=args.reviewed_sha256,
        )
    except (
        InvalidObservation,
        OSError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
    ) as error:
        print(str(error), file=sys.stderr)
        return 2
    print(
        json.dumps(
            {"report": str(args.output / "report.json"), "passed": report.get("passed")}
        )
    )
    return int(report.get("passed") is False)


if __name__ == "__main__":
    sys.exit(main())
