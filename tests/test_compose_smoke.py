import json
import runpy
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "compose_smoke.py"
JOB_ID = "00000000-0000-0000-0000-000000000001"
RESPONSES = {
    "r0002": {"route": "auto_accepted", "decision_reason": "accepted", "job_id": JOB_ID},
    "r0001": {"route": "queued_for_review", "decision_reason": "below_threshold", "job_id": JOB_ID},
    "bad": {"route": "needs_attention", "decision_reason": None, "job_id": None},
}


@pytest.fixture
def webhook():
    responses = {
        receipt_id: (200, {"receipt_id": receipt_id, "issue_codes": [], **fields})
        for receipt_id, fields in RESPONSES.items()
    }
    requests = []
    transient_404 = set()
    starting_up = set()

    class Handler(BaseHTTPRequestHandler):
        def reply(self, status, body, byte_delay=0, chunked=False):
            payload = json.dumps(body).encode() if isinstance(body, dict) else body
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            if chunked:
                self.send_header("Transfer-Encoding", "chunked")
                payload = b"0\r\nX-Trailer: " + payload + b"\r\n\r\n"
            else:
                self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            if not byte_delay:
                self.wfile.write(payload)
                return
            try:
                for byte in payload:
                    self.wfile.write(bytes([byte]))
                    time.sleep(byte_delay)
            except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
                pass

        def do_GET(self):
            requests.append(self.path)
            if self.path == "/healthz":
                self.reply(200, {"status": "ok"})
            else:
                self.reply(400, {"error": "unexpected health path"})

        def do_POST(self):
            requests.append(self.path)
            url = urlsplit(self.path)
            (receipt_id,) = parse_qs(url.query).get("receipt_id", [""])
            png = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            if (
                url.path != "/webhook/vireceipt-intake"
                or self.headers.get("Content-Type") != "image/png"
                or not png.startswith(b"\x89PNG\r\n\x1a\n")
                or not png.endswith(b"IEND\xaeB`\x82")
                or receipt_id not in responses
            ):
                self.reply(400, {"error": "unexpected webhook request"})
            elif receipt_id in starting_up:
                starting_up.remove(receipt_id)
                self.reply(200, b"n8n is starting up. Please wait")
            elif receipt_id in transient_404:
                transient_404.remove(receipt_id)
                self.reply(404, {"message": "The webhook is not registered yet"})
            else:
                self.reply(*responses[receipt_id])

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=0.01))
        thread.start()
        try:
            yield (
                f"http://127.0.0.1:{server.server_port}/",
                responses,
                requests,
                transient_404,
                starting_up,
            )
        finally:
            server.shutdown()
            thread.join(timeout=2)


@pytest.mark.parametrize("retry", [False, True], ids=["ready", "webhook-starting"])
def test_n8n_smoke_checks_and_summarizes_all_three_routes(webhook, retry, capsys):
    base_url, _, requests, transient_404, _ = webhook
    if retry:
        transient_404.add("r0002")

    main = runpy.run_path(str(SCRIPT))["main"]
    assert main(["--n8n-url", base_url]) == 0

    result = capsys.readouterr()
    assert len(result.out.splitlines()) == 1
    assert json.loads(result.out) == RESPONSES
    assert result.err == ""
    first_webhook = "/webhook/vireceipt-intake?receipt_id=r0002"
    assert requests == [
        "/healthz",
        *([first_webhook, first_webhook] if retry else [first_webhook]),
        "/webhook/vireceipt-intake?receipt_id=r0001",
        "/webhook/vireceipt-intake?receipt_id=bad",
    ]


@pytest.mark.parametrize(
    "receipt_id,status,body,diagnostic",
    [
        ("r0002", 200, {"route": "queued_for_review"}, '"route": "queued_for_review"'),
        ("r0001", 200, {"decision_reason": "accepted"}, '"decision_reason": "accepted"'),
        ("bad", 200, {"job_id": JOB_ID}, JOB_ID),
        (
            "bad",
            200,
            {"receipt_id": "bad", "route": "needs_attention"},
            '"route": "needs_attention"',
        ),
        ("r0002", 500, b"workflow execution failed", "workflow execution failed"),
        ("r0002", 200, b"not JSON", "not JSON"),
    ],
    ids=[
        "wrong-route",
        "wrong-reason",
        "non-null-job",
        "missing-job",
        "http-error",
        "invalid-json",
    ],
)
def test_n8n_smoke_reports_the_actual_failed_response(
    webhook, receipt_id, status, body, diagnostic, capsys
):
    base_url, responses, _, _, _ = webhook
    if isinstance(body, dict) and "receipt_id" not in body:
        body = {**responses[receipt_id][1], **body}
    responses[receipt_id] = status, body

    main = runpy.run_path(str(SCRIPT))["main"]
    assert main(["--n8n-url", base_url]) == 1

    result = capsys.readouterr()
    assert result.out == ""
    assert f"receipt_id={receipt_id}" in result.err
    assert diagnostic in result.err


def test_n8n_smoke_stops_retrying_a_webhook_that_never_registers(webhook, monkeypatch, capsys):
    base_url, responses, requests, _, _ = webhook
    responses["r0002"] = 404, {"message": "still not registered"}
    main = runpy.run_path(str(SCRIPT))["main"]
    monkeypatch.setitem(main.__globals__, "N8N_WEBHOOK_TIMEOUT", 0.5)

    assert main(["--n8n-url", base_url]) == 1

    assert requests.count("/webhook/vireceipt-intake?receipt_id=r0002") >= 2
    assert "HTTP 404" in (error := capsys.readouterr().err)
    assert "still not registered" in error


def test_n8n_smoke_retries_while_n8n_is_still_starting_up(webhook, capsys):
    base_url, _, requests, _, starting_up = webhook
    starting_up.add("r0002")

    main = runpy.run_path(str(SCRIPT))["main"]
    assert main(["--n8n-url", base_url]) == 0

    assert json.loads(capsys.readouterr().out) == RESPONSES
    first_webhook = "/webhook/vireceipt-intake?receipt_id=r0002"
    assert requests.count(first_webhook) == 2


@pytest.mark.parametrize("receipt_id", ["r0002", "r0001"])
@pytest.mark.parametrize("job_id", [None, "", 42])
def test_n8n_smoke_requires_a_nonempty_job_id(webhook, receipt_id, job_id, capsys):
    base_url, responses, _, _, _ = webhook
    body = {**responses[receipt_id][1], "job_id": job_id}
    responses[receipt_id] = 200, body
    main = runpy.run_path(str(SCRIPT))["main"]

    assert main(["--n8n-url", base_url]) == 1
    error = capsys.readouterr().err
    assert f"receipt_id={receipt_id}" in error
    assert "expected a non-empty string job_id" in error
    assert json.dumps(body) in error


@pytest.mark.parametrize("status,chunked", [(200, False), (404, False), (200, True)])
def test_n8n_smoke_deadline_includes_a_slow_response_body(
    webhook, status, chunked, monkeypatch, capsys
):
    base_url, responses, _, _, _ = webhook
    responses["r0002"] = status, responses["r0002"][1], 0.01, chunked
    main = runpy.run_path(str(SCRIPT))["main"]
    monkeypatch.setitem(main.__globals__, "N8N_WEBHOOK_TIMEOUT", 0.3)

    started = time.monotonic()
    assert main(["--n8n-url", base_url]) == 1
    error = capsys.readouterr().err
    assert "receipt_id=r0002: timed out reading webhook body" in error
    assert time.monotonic() - started < 1
