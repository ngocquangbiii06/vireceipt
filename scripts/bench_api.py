"""Measure API/storage plumbing overhead on a running synthetic-extractor demo."""

import argparse
import json
import math
import platform
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from http.client import HTTPException
from itertools import count, islice
from pathlib import Path
from time import perf_counter
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, OpenerDirector, Request, build_opener

from compose_smoke import _sample_png

NOTE = (
    "synthetic extractor: measures API/storage plumbing overhead only; "
    "no OCR or model quality or speed claim"
)
TIMEOUT_SECONDS = 10


class _NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _server_latency(
    opener: OpenerDirector, base_url: str, since: str
) -> dict[str, float | None] | None:
    url = f"{base_url}/v1/metrics?{urlencode({'since': since})}"
    try:
        with opener.open(url, timeout=TIMEOUT_SECONDS) as response:
            latency = json.load(response)["latency_ms"]
        values = {key: latency[key] for key in ("p50", "p95")}
    except HTTPError as error:
        error.close()
        return None
    except (OSError, HTTPException, ValueError, TypeError, KeyError):
        return None
    if any(
        value is not None
        and not (type(value) is int or isinstance(value, float) and math.isfinite(value))
        for value in values.values()
    ):
        return None
    return values


def _benchmark(
    opener: OpenerDirector, args: argparse.Namespace, png: bytes, concurrency: int, ids: count
) -> dict:
    def send(index: int) -> tuple[bool, float]:
        request = Request(
            f"{args.base_url}/v1/extract?receipt_id=r{index % 10000:04d}",
            data=png,
            headers={"Content-Type": "image/png"},
        )
        started = perf_counter()
        try:
            try:
                response = opener.open(request, timeout=TIMEOUT_SECONDS)
            except HTTPError as error:
                response = error
            with response:
                response.read()
                succeeded = 200 <= response.getcode() < 300
        except (OSError, HTTPException):
            succeeded = False
        return succeeded, (perf_counter() - started) * 1000

    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        warmup_failed = sum(not ok for ok, _ in pool.map(send, islice(ids, args.warmup)))
        since = datetime.now(UTC).isoformat()
        started = perf_counter()
        outcomes = list(pool.map(send, islice(ids, args.requests)))
        wall_seconds = perf_counter() - started

    latencies = sorted(elapsed for _, elapsed in outcomes)
    succeeded = sum(ok for ok, _ in outcomes)
    percentiles = {
        f"p{p}": latencies[math.ceil(p * len(latencies) / 100) - 1] for p in (50, 95, 99)
    }
    return {
        "concurrency": concurrency,
        "succeeded": succeeded,
        "failed": args.requests - succeeded,
        "warmup_failed": warmup_failed,
        "wall_seconds": wall_seconds,
        "requests_per_second": args.requests / wall_seconds,
        "client_latency_ms": {**percentiles, "max": latencies[-1]},
        "server_metrics_since": since,
        "server_latency_ms": _server_latency(opener, args.base_url, since),
    }


def main(argv: list[str] | None = None) -> int:
    """Run each concurrency setting and write a JSON benchmark report."""
    parser = argparse.ArgumentParser(description=__doc__, epilog=NOTE)
    parser.add_argument("--base-url", required=True, help="Base URL of the running demo API")
    parser.add_argument("--requests", type=int, default=200, help="Measured requests per setting")
    parser.add_argument("--concurrency", type=int, nargs="+", default=[1, 4], help="Worker counts")
    parser.add_argument("--warmup", type=int, default=5, help="Unmeasured requests per setting")
    parser.add_argument("--out", required=True, type=Path, help="Path for the JSON report")
    parser.add_argument("--overwrite", action="store_true", help="Replace an existing report")
    args = parser.parse_args(argv)
    if args.requests < 1 or min(args.concurrency) < 1 or args.warmup < 0:
        parser.error("--requests and --concurrency must be positive and --warmup non-negative")
    try:
        url = urlsplit(args.base_url)
        if (
            url.scheme not in ("http", "https")
            or not url.hostname
            or url.query
            or url.fragment
            or "#" in args.base_url
            or "?" in args.base_url
        ):
            raise ValueError("expected an HTTP(S) base URL without a query or fragment")
        _ = url.port  # Validate before opening the output file.
        args.base_url = args.base_url.rstrip("/")
    except ValueError as error:
        parser.error(f"invalid --base-url: {error}")
    try:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        output = args.out.open("w" if args.overwrite else "x", encoding="utf-8")
    except FileExistsError:
        parser.error(f"{args.out} already exists. Use --overwrite to replace it.")
    except OSError as error:
        parser.error(f"cannot open --out: {error}")

    with output:
        png, ids = _sample_png(), count(1)
        opener = build_opener(_NoRedirects)
        runs = [_benchmark(opener, args, png, concurrency, ids) for concurrency in args.concurrency]
        report = {
            "note": NOTE,
            "platform": platform.platform(),
            "requests": args.requests,
            "warmup": args.warmup,
            "runs": runs,
        }
        output.write(json.dumps(report, indent=2, allow_nan=False) + "\n")
    return int(any(run["failed"] or run["warmup_failed"] for run in runs))


if __name__ == "__main__":
    raise SystemExit(main())
