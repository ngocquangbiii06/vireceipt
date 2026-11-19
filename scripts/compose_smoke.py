"""Check the demo API or n8n intake on a running Compose stack."""

import argparse
import json
import struct
import sys
import time
import zlib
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
        except (OSError, ValueError):
            pass
        time.sleep(min(0.25, max(0.0, deadline - time.monotonic())))
    raise TimeoutError("/healthz never reported ready")


def _post_webhook(url: str, png: bytes, deadline: float) -> str:
    request = Request(url, data=png, headers={"Content-Type": "image/png"})
    last_404 = None
    while (remaining := deadline - time.monotonic()) > 0:
        try:
            with urlopen(request, timeout=min(remaining, 5.0)) as response:
                text = response.read().decode("utf-8", errors="replace")
            if "n8n is starting up" not in text:
                return text
            # /healthz can turn green before the webhook routes are served.
            last_404 = f"n8n still starting: {text!r}"
            time.sleep(min(0.25, max(0.0, deadline - time.monotonic())))
            continue
        except HTTPError as error:
            with error:
                detail = f"HTTP {error.code}: {error.read().decode('utf-8', errors='replace')}"
            if error.code != 404:
                raise ValueError(detail) from error
            last_404 = detail
            time.sleep(min(0.25, max(0.0, deadline - time.monotonic())))
    raise TimeoutError(last_404 or "webhook deadline expired")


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
