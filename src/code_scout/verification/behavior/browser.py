"""Optional offline Chromium workflow observations using reviewed local HTML."""

from __future__ import annotations

import hashlib
import json
import re
from importlib.metadata import PackageNotFoundError, version

from code_scout.verification.behavior.comparison import InvalidObservation, parse_json

PLAYWRIGHT_VERSION = "1.57.0"
BROWSER_VERSION = "143.0.7499.4"
_ORIGIN = "http://scout.invalid/"
_VIEWPORT = {"width": 1280, "height": 800}
_TIMEOUT = 2000
_MAX_BYTES = 1024 * 1024
_ID = re.compile(r"[a-z][a-z0-9-]{0,39}")


def _invalid(reason):
    return InvalidObservation("browser observation", reason)


def _encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def _workflow(raw, limit):
    spec = parse_json(raw, max_json_bytes=limit, side="browser workflow")
    if not isinstance(spec, list) or not 1 <= len(spec) <= 20:
        raise _invalid("Expected 1 to 20 checkpoints")
    ids = set()
    for checkpoint in spec:
        if not isinstance(checkpoint, dict) or checkpoint.keys() != {
            "id",
            "click",
            "wait_ms",
            "selectors",
        }:
            raise _invalid("Invalid checkpoint fields")
        name = checkpoint["id"]
        if not isinstance(name, str) or not _ID.fullmatch(name) or name in ids:
            raise _invalid("Invalid or duplicate checkpoint ID")
        ids.add(name)
        selectors = checkpoint["selectors"]
        if not isinstance(selectors, list) or not 1 <= len(selectors) <= 20:
            raise _invalid("Expected nonempty selector coverage")
        click = checkpoint["click"]
        if any(not isinstance(s, str) or not 0 < len(s) <= 256 for s in selectors):
            raise _invalid("Invalid selector")
        if len(set(selectors)) != len(selectors):
            raise _invalid("Duplicate selector")
        if click is not None and (
            not isinstance(click, str) or not 0 < len(click) <= 256
        ):
            raise _invalid("Invalid click selector")
        wait = checkpoint["wait_ms"]
        if type(wait) is not int or not 0 <= wait <= 1000:
            raise _invalid("Invalid checkpoint wait")
    return spec


def _checkpoint(page, checkpoint):
    click = checkpoint["click"]
    action = None
    if click is not None:
        locator = page.locator(click)
        action = locator.count() == 1 and locator.is_visible() and locator.is_enabled()
        if action:
            locator.click(timeout=_TIMEOUT)
    if checkpoint["wait_ms"]:
        page.wait_for_timeout(checkpoint["wait_ms"])
    values = {}
    for selector in checkpoint["selectors"]:
        locator = page.locator(selector)
        count = locator.count()
        if count > 100:
            raise _invalid("DOM match limit exceeded")
        nodes = []
        for node in locator.all():
            visible = node.is_visible()
            dom = node.evaluate("""el => ({
                tag: el.tagName, role: el.getAttribute('role'),
                disabled: el.matches(':disabled'), checked: el.checked ?? null,
                value: el.value ?? null, text: el.innerText ?? el.textContent})""")
            if not visible:
                dom["text"] = dom["value"] = None
            nodes.append({"visible": visible, **dom})
        values[selector] = nodes
    return {"id": checkpoint["id"], "action_succeeded": action, "dom": values}


def observe_browser(
    *,
    workflow: bytes,
    html: bytes,
    max_json_bytes: int = _MAX_BYTES,
    capture=None,
):
    """Return bounded checkpoint JSON for a fresh, locally fulfilled document.

    Call in a separately installed Playwright environment from a protected
    observer with a process deadline. Exact JSON comparison with an approved
    baseline checks all observed values, DOM properties and action outcomes.
    """
    if type(max_json_bytes) is not int or not 0 < max_json_bytes <= _MAX_BYTES:
        raise _invalid("Invalid observation byte limit")
    spec = _workflow(workflow, max_json_bytes)
    if not html or len(html) > max_json_bytes:
        raise _invalid("Invalid HTML fixture size")
    try:
        body = html.decode("utf-8")
        if version("playwright") != PLAYWRIGHT_VERSION:
            raise _invalid("Unexpected Playwright version")
        from playwright.sync_api import Error, sync_playwright
    except (ImportError, PackageNotFoundError, UnicodeError) as error:
        raise _invalid("Optional browser environment unavailable") from error

    blocked = []
    checkpoints = []
    try:
        phase = "driver startup"
        with sync_playwright() as playwright:
            phase = "Chromium launch"
            browser = playwright.chromium.launch(
                timeout=_TIMEOUT, args=["--host-resolver-rules=MAP * ~NOTFOUND"]
            )
            try:
                if browser.version != BROWSER_VERSION:
                    raise _invalid("Unexpected Chromium version")
                phase = "context creation"
                context = browser.new_context(
                    viewport=_VIEWPORT,
                    locale="en-US",
                    timezone_id="UTC",
                    reduced_motion="reduce",
                    service_workers="block",
                )
                context.set_default_timeout(_TIMEOUT)

                def route_request(route):
                    request = route.request
                    if request.url == _ORIGIN and request.is_navigation_request():
                        route.fulfill(
                            status=200,
                            content_type="text/html",
                            body=body,
                            headers={
                                "Content-Security-Policy": (
                                    "default-src 'none'; script-src 'unsafe-inline'; "
                                    "style-src 'unsafe-inline'; connect-src 'none'"
                                )
                            },
                        )
                    else:
                        blocked.append(True)
                        route.abort()

                context.route("**/*", route_request)
                phase = "page creation"
                page = context.new_page()
                phase = "navigation"
                page.goto(_ORIGIN, wait_until="load", timeout=_TIMEOUT)
                if capture is not None:
                    phase = "visual setup"
                    page.add_style_tag(
                        content="""
                        *, *::before, *::after {
                            font-family: monospace !important;
                            animation: none !important;
                            transition: none !important;
                        }
                    """
                    )
                    page.evaluate("document.fonts.ready")
                for checkpoint in spec:
                    phase = "checkpoint"
                    checkpoints.append(_checkpoint(page, checkpoint))
                    if capture is not None:
                        phase = "capture"
                        capture(page, checkpoint)
                    if page.url != _ORIGIN or blocked or len(context.pages) != 1:
                        raise _invalid("Unexpected browser navigation or request")
                    parse_json(_encode(checkpoints), max_json_bytes=max_json_bytes)
            finally:
                browser.close()
    except (Error, OSError):
        raise _invalid(f"Browser collection unavailable during {phase}") from None
    document = _encode(
        {
            "observer": {
                "playwright": PLAYWRIGHT_VERSION,
                "chromium": BROWSER_VERSION,
                "viewport": _VIEWPORT,
                "origin": _ORIGIN,
                "timeout_ms": _TIMEOUT,
            },
            "workflow_sha256": hashlib.sha256(workflow).hexdigest(),
            "checkpoints": checkpoints,
        }
    )
    parse_json(document, max_json_bytes=max_json_bytes)
    return document
