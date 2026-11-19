"""Check the demo API or n8n intake on a running Compose stack."""

import argparse
import json
import struct
import sys
import time
import zlib
from contextlib import suppress
from http.client import HTTPException, HTTPResponse
from socket import SHUT_RD
from threading import Event, Timer
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen

N8N_WEBHOOK_TIMEOUT = 60.0


def _sample_png() -> bytes:
    def chunk(kind: bytes, content: bytes) -> bytes:
        payload = kind + content
        return struct.pack(">I", len(content)) + payload + struct.pack(">I", zlib.crc32(payload))

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(b"\x00\xff"))
        + chunk(b"IEND", b"")
    )


def _request_json(
    base_url: str, path: str, *, png: bytes | None = None, timeout: float = 5.0
) -> dict[str, Any]:
    headers = {"Content-Type": "image/png"} if png is not None else {}
    request = Request(base_url + path, data=png, headers=headers)
    with urlopen(request, timeout=timeout) as response:
        body = json.load(response)
    if not isinstance(body, dict):
        raise ValueError(f"{path} did not return a JSON object")
    return body


def _wait_for_health(base_url: str, timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    while (remaining := deadline - time.monotonic()) > 0:
        try:
            if (
                _request_json(base_url, "/healthz", timeout=min(remaining, 2.0)).get("status")
                == "ok"
            ):
                return
        except (OSError, ValueError, HTTPException):
            pass
        time.sleep(min(0.25, max(0.0, deadline - time.monotonic())))
    raise TimeoutError("/healthz never reported ready")


def _read_webhook_body(response: HTTPResponse, deadline: float) -> str:
    timeout_message = "timed out reading webhook body"
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError(timeout_message)

    interrupted = Event()
    # A chunked response can block inside read1 while reading framing or trailers.
    # urllib has no public API for interrupting that read on its response socket.
    connection = response.fp.raw._sock

    def interrupt_read() -> None:
        interrupted.set()
        with suppress(OSError):
            connection.shutdown(SHUT_RD)

    timer = Timer(remaining, interrupt_read)
    timer.daemon = True
    timer.start()
    body = bytearray()
    try:
        while not interrupted.is_set() and time.monotonic() < deadline:
            chunk = response.read1(4096)
            if not chunk:
                break
            body.extend(chunk)
    except (OSError, HTTPException) as error:
        if interrupted.is_set() or time.monotonic() >= deadline or isinstance(error, TimeoutError):
            raise TimeoutError(timeout_message) from error
        raise
    finally:
        timer.cancel()

    if interrupted.is_set() or time.monotonic() >= deadline:
        raise TimeoutError(timeout_message)
    if response.length:
        raise ValueError("incomplete webhook body")
    return body.decode("utf-8", errors="replace")


def _post_webhook(url: str, png: bytes, deadline: float) -> str:
    request = Request(url, data=png, headers={"Content-Type": "image/png"})
    last_retry = None
    while (remaining := deadline - time.monotonic()) > 0:
        try:
            response = urlopen(request, timeout=min(remaining, 5.0))
        except HTTPError as error:
            with error:
                detail = f"HTTP {error.code}: {_read_webhook_body(error.fp, deadline)}"
            if error.code != 404:
                raise ValueError(detail) from error
            last_retry = detail
        else:
            with response:
                text = _read_webhook_body(response, deadline)
            if "n8n is starting up" not in text:
                return text
            # /healthz can turn green before the webhook routes are served.
            last_retry = f"n8n still starting: {text!r}"
        time.sleep(min(0.25, max(0.0, deadline - time.monotonic())))
    message = "webhook deadline expired"
    raise TimeoutError(f"{message}; last response: {last_retry}" if last_retry else message)


def _check_n8n(base_url: str) -> dict[str, dict[str, Any]]:
    _wait_for_health(base_url)
    png = _sample_png()
    cases = {
        "r0002": {"route": "auto_accepted", "decision_reason": "accepted"},
        "r0001": {"route": "queued_for_review", "decision_reason": "below_threshold"},
        "bad": {"route": "needs_attention", "job_id": None},
    }
    results = {}
    deadline = time.monotonic() + N8N_WEBHOOK_TIMEOUT
    for receipt_id, fields in cases.items():
        path = f"/webhook/vireceipt-intake?receipt_id={receipt_id}"
        try:
            raw = _post_webhook(base_url + path, png, deadline)
        except TimeoutError as error:
            raise TimeoutError(f"{path}: {error}") from error
        except (OSError, ValueError) as error:
            raise ValueError(f"{path}: {error}") from error
        try:
            body = json.loads(raw)
        except json.JSONDecodeError as error:
            raise ValueError(f"{path} returned invalid JSON: {raw!r}") from error

        expected = {"receipt_id": receipt_id, **fields}
        if not isinstance(body, dict) or any(
            key not in body or body[key] != value for key, value in expected.items()
        ):
            raise ValueError(f"{path} expected {json.dumps(expected)}, got {raw}")
        job_id = body.get("job_id")
        if receipt_id != "bad" and (not isinstance(job_id, str) or not job_id):
            raise ValueError(f"{path} expected a non-empty string job_id, got {raw}")
        results[receipt_id] = {key: body.get(key) for key in ("route", "decision_reason", "job_id")}
    return results


def main(argv: list[str] | None = None) -> int:
    """Run the smoke checks against the supplied demo base URL."""
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--base-url", help="Base URL of the published demo API")
    target.add_argument("--n8n-url", help="Base URL of the published n8n service")
    args = parser.parse_args(argv)
    try:
        if args.n8n_url is not None:
            print(json.dumps(_check_n8n(args.n8n_url.rstrip("/"))))
            return 0

        base_url = args.base_url.rstrip("/")
        _wait_for_health(base_url)
        prediction = _request_json(base_url, "/v1/extract?receipt_id=r0001", png=_sample_png())
        job_id = prediction.get("job_id")
        if not job_id or prediction.get("id") != "r0001" or prediction.get("decision") != "review":
            raise ValueError("/v1/extract did not return the saved demo prediction")
        items = _request_json(base_url, "/v1/requests").get("items")
        if not isinstance(items, list) or not any(
            isinstance(item, dict) and item.get("job_id") == job_id for item in items
        ):
            raise ValueError("/v1/requests does not contain the saved job")
        total = _request_json(base_url, "/v1/metrics").get("total")
        if type(total) is not int or total < 1:
            raise ValueError("/v1/metrics did not report any saved jobs")
    except (OSError, ValueError) as error:
        print(f"Compose smoke failed: {error}", file=sys.stderr)
        return 1

    print(f"Compose smoke passed (job {job_id})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
