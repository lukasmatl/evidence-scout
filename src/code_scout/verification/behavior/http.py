"""Opt-in observations from a reviewed loopback HTTP fixture."""

from __future__ import annotations

import hashlib
import http.client
import ipaddress
import json
import math
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from urllib.parse import urlsplit

from code_scout.verification.behavior.comparison import parse_json


class HTTPUnavailable(ValueError):
    """The endpoint could not supply a usable observation."""


@dataclass(frozen=True)
class HTTPObservation:
    document: bytes
    status_matches: bool


def _encode(value):
    # Preserve the exact decimal values used by the JSON comparator.
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return (
            "{"
            + ",".join(
                json.dumps(k) + ":" + _encode(v) for k, v in sorted(value.items())
            )
            + "}"
        )
    if isinstance(value, list):
        return "[" + ",".join(map(_encode, value)) + "]"
    return json.dumps(value, ensure_ascii=True, allow_nan=False)


def observe_http(
    *,
    origin: str,
    fixture: bytes,
    expected_status: int,
    response_fields: tuple[str, ...],
    timeout: float = 3,
    max_response_bytes: int = 1024 * 1024,
    authorization: str | None = None,
    reset_disposable: Callable[[], None] | None = None,
) -> HTTPObservation:
    """Collect JSON using a fixed reviewed origin and a protected request fixture.

    POST requires a caller-owned disposable fixture reset before and after use.
    Only reviewed top-level response fields are retained; callers must select
    fields whose contents are safe to retain, including nested values.
    """
    try:
        base = urlsplit(origin)
        ip = ipaddress.ip_address(base.hostname or "")
        port = base.port
    except ValueError as error:
        raise HTTPUnavailable("Invalid approved HTTP origin") from error
    if (
        base.scheme != "http"
        or not ip.is_loopback
        or port is None
        or base.path not in ("", "/")
        or base.query
        or base.fragment
        or base.username is not None
        or base.password is not None
    ):
        raise HTTPUnavailable("Expected a fixed loopback HTTP origin with port")
    if (
        not math.isfinite(timeout)
        or not 0 < timeout <= 30
        or type(max_response_bytes) is not int
        or not 0 < max_response_bytes <= 16 * 1024 * 1024
        or type(expected_status) is not int
        or not 200 <= expected_status <= 599
        or 300 <= expected_status < 400
        or not response_fields
        or len(set(response_fields)) != len(response_fields)
        or any(not isinstance(field, str) or not field for field in response_fields)
    ):
        raise HTTPUnavailable("Invalid HTTP observation requirements")
    try:
        request = parse_json(fixture, max_json_bytes=1024 * 1024, side="HTTP fixture")
    except ValueError as error:
        raise HTTPUnavailable("Invalid HTTP request JSON") from error
    if not isinstance(request, dict) or request.keys() not in (
        {"method", "route"},
        {"method", "route", "body"},
    ):
        raise HTTPUnavailable("Invalid HTTP request fixture")
    method, route = request["method"], request["route"]
    if (
        method not in ("GET", "POST")
        or not isinstance(route, str)
        or not route.startswith("/")
        or route.startswith("//")
        or "\\" in route
        or "#" in route
        or any(ord(char) <= 32 or ord(char) >= 127 for char in route)
        or (method == "GET" and "body" in request)
        or (method == "POST" and ("body" not in request or reset_disposable is None))
    ):
        raise HTTPUnavailable("Unsafe HTTP request fixture")
    if authorization is not None and not authorization.strip():
        raise HTTPUnavailable("Invalid authorization value")
    config = dict(
        host=str(ip),
        port=port,
        method=method,
        route=route,
        body=_encode(request["body"]) if "body" in request else None,
        authorization=authorization,
        timeout=timeout,
        limit=max_response_bytes,
    )
    if reset_disposable is not None:
        reset_disposable()
    try:
        # A process deadline also bounds slow-drip headers/body, unlike a socket
        # inactivity timeout. No proxy lookup, redirect handler or retries.
        result = subprocess.run(
            [sys.executable, "-m", __name__],
            input=json.dumps(config).encode(),
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise HTTPUnavailable("HTTP collection unavailable") from error
    finally:
        if reset_disposable is not None:
            reset_disposable()
    if result.returncode:
        raise HTTPUnavailable("HTTP collection unavailable")
    status_line, _, body = result.stdout.partition(b"\n")
    status = int(status_line)
    try:
        value = parse_json(
            body, max_json_bytes=max_response_bytes, side="HTTP response"
        )
    except ValueError as error:
        raise HTTPUnavailable("Invalid HTTP JSON response") from error
    if not isinstance(value, dict) or any(
        field not in value for field in response_fields
    ):
        raise HTTPUnavailable("Missing reviewed JSON response fields")
    document = _encode(
        {
            "method": method,
            "request_sha256": hashlib.sha256(fixture).hexdigest(),
            "status": status,
            "body": {field: value[field] for field in response_fields},
        }
    ).encode()
    # Avoid accidental retention of echoed authorization values.
    if authorization and any(
        token and json.dumps(token)[1:-1].encode() in document
        for token in (authorization, authorization.split()[-1])
    ):
        raise HTTPUnavailable("Credential found in projected response")
    return HTTPObservation(document, status == expected_status)


def _worker():
    config = json.load(sys.stdin)
    connection = http.client.HTTPConnection(
        config["host"], config["port"], timeout=config["timeout"]
    )
    try:
        headers = {"Accept": "application/json"}
        if config["authorization"]:
            headers["Authorization"] = config["authorization"]
        if config["body"] is not None:
            headers["Content-Type"] = "application/json"
        connection.request(config["method"], config["route"], config["body"], headers)
        response = connection.getresponse()
        if (
            not 200 <= response.status <= 599
            or 300 <= response.status < 400
            or response.headers.get_content_type() != "application/json"
        ):
            return 2
        body = response.read(config["limit"] + 1)
        if len(body) > config["limit"] or response.length not in (None, 0):
            return 2
        sys.stdout.buffer.write(str(response.status).encode() + b"\n" + body)
        return 0
    except (OSError, ValueError, http.client.HTTPException):
        return 2
    finally:
        connection.close()


if __name__ == "__main__":
    raise SystemExit(_worker())
