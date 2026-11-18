"""Check the demo API, persisted queue and metrics on a running Compose stack."""

import argparse
import json
import struct
import sys
import time
import zlib
from typing import Any
from urllib.request import Request, urlopen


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


def main(argv: list[str] | None = None) -> int:
    """Run the smoke checks against the supplied demo base URL."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True)
    base_url = parser.parse_args(argv).base_url.rstrip("/")
    try:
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
