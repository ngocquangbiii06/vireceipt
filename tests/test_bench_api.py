import json
import re
import subprocess
import sys
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import parse_qs, urlsplit

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "bench_api.py"


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    failures, calls = {}, []
    metrics = {"latency_ms": {"p50": 1.25, "p95": 2.5}}

    class Handler(BaseHTTPRequestHandler):
        def reply(self, status, value):
            data = json.dumps(value).encode()
            self.send_response(status)
            if status == 302:
                self.send_header("Location", "/v1/metrics")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            calls.append(self.path)
            png = self.rfile.read(int(self.headers["Content-Length"]))
            match = re.fullmatch(r"/v1/extract\?receipt_id=(r[0-9]{4})", self.path)
            if (
                not match
                or self.headers["Content-Type"] != "image/png"
                or not (png.startswith(b"\x89PNG\r\n\x1a\n") and png.endswith(b"IEND\xaeB`\x82"))
            ):
                self.reply(400, {})
                return
            self.reply(failures.get(match[1], 200), {})

        def do_GET(self):
            calls.append(self.path)
            url = urlsplit(self.path)
            if url.path != "/v1/metrics" or not metrics:
                self.reply(404, {})
                return
            self.reply(200, metrics)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=lambda: server.serve_forever(poll_interval=0.01))
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/", failures, calls, metrics
        finally:
            server.shutdown()
            thread.join(timeout=2)


def bench(base_url, out, *options):
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--base-url", base_url, "--out", str(out), *options],
        capture_output=True,
        text=True,
        timeout=15,
    )


def test_reports_each_concurrency_without_warmup_samples(api, tmp_path):
    base_url, _, calls, _ = api
    out = tmp_path / "runs" / "bench.json"
    result = bench(base_url, out, "--requests", "3", "--warmup", "1")

    assert result.returncode == 0, result.stderr
    assert [len(calls), calls[4].split("?")[0], calls[9].split("?")[0]] == [
        10,
        "/v1/metrics",
        "/v1/metrics",
    ]
    windows = [
        datetime.fromisoformat(parse_qs(urlsplit(calls[i]).query)["since"][0]) for i in (4, 9)
    ]
    assert windows[0] < windows[1]
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["note"] == (
        "synthetic extractor: measures API/storage plumbing overhead only; "
        "no OCR or model quality or speed claim"
    )
    assert report["platform"]
    assert report["requests"] == 3
    assert report["warmup"] == 1
    assert [run["concurrency"] for run in report["runs"]] == [1, 4]
    for run in report["runs"]:
        assert (run["succeeded"], run["failed"], run["warmup_failed"]) == (3, 0, 0)
        assert run["wall_seconds"] > 0
        assert run["requests_per_second"] == pytest.approx(3 / run["wall_seconds"])
        client = run["client_latency_ms"]
        assert 0 < client["p50"] <= client["p95"] <= client["p99"] <= client["max"]
        assert run["server_latency_ms"] == {"p50": 1.25, "p95": 2.5}


def test_http_failures_return_one_with_report_even_without_metrics(api, tmp_path):
    base_url, failures, calls, metrics = api
    failures.update(r0001=503, r0002=500, r0003=422, r0004=502, r0005=302)
    metrics.clear()
    out = tmp_path / "bench.json"
    result = bench(base_url, out, "--requests", "2", "--warmup", "1", "--concurrency", "2", "3")

    assert result.returncode == 1, result.stderr
    assert "/v1/metrics" not in calls  # The redirect target was not followed.
    runs = json.loads(out.read_text(encoding="utf-8"))["runs"]
    assert [run["concurrency"] for run in runs] == [2, 3]
    assert [(run["succeeded"], run["failed"], run["warmup_failed"]) for run in runs] == [
        (0, 2, 1),
        (1, 1, 1),
    ]
    assert runs[0]["client_latency_ms"]["p50"] > 0
    assert all(run["server_latency_ms"] is None for run in runs)


def test_existing_output_requires_overwrite_before_sending_requests(api, tmp_path):
    base_url, _, calls, _ = api
    out = tmp_path / "bench.json"
    out.write_text("original", encoding="utf-8")
    options = ("--requests", "1", "--warmup", "0", "--concurrency", "1")

    rejected = bench(base_url, out, *options)
    assert rejected.returncode == 2
    assert "--overwrite" in rejected.stderr
    assert out.read_text(encoding="utf-8") == "original"
    assert calls == []

    result = bench(base_url, out, *options, "--overwrite")
    assert result.returncode == 0, result.stderr
    assert json.loads(out.read_text(encoding="utf-8"))["runs"][0]["succeeded"] == 1
