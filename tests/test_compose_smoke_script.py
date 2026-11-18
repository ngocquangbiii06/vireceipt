import json
import runpy
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "compose_smoke.py"
JOB_ID = "00000000-0000-0000-0000-000000000001"


@pytest.mark.parametrize(
    "queue_has_job,metrics_total,exit_code",
    [(True, 1, 0), (False, 1, 1), (True, 0, 1)],
)
def test_smoke_checks_the_uploaded_job_and_metrics(queue_has_job, metrics_total, exit_code, capsys):
    requests = []
    uploads = []

    class Handler(BaseHTTPRequestHandler):
        def reply(self, body, status=200):
            payload = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self):
            requests.append(("GET", self.path))
            if self.path == "/healthz":
                if len(requests) == 1:
                    self.reply({"status": "starting"}, 503)
                else:
                    self.reply({"status": "ok"})
            elif self.path == "/v1/requests":
                self.reply({"items": [{"job_id": JOB_ID}] if queue_has_job else []})
            elif self.path == "/v1/metrics":
                self.reply({"total": metrics_total})
            else:
                self.reply({}, 404)

        def do_POST(self):
            requests.append(("POST", self.path))
            payload = self.rfile.read(int(self.headers["Content-Length"]))
            uploads.append((self.headers.get("Content-Type"), payload))
            self.reply({"id": "r0001", "job_id": JOB_ID, "decision": "review"})

        def log_message(self, *args):
            pass

    main = runpy.run_path(str(SCRIPT))["main"]
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=0.01))
        thread.start()
        try:
            assert main(["--base-url", f"http://127.0.0.1:{server.server_port}/"]) == exit_code
        finally:
            server.shutdown()
            thread.join(timeout=2)

    expected = [
        ("GET", "/healthz"),
        ("GET", "/healthz"),
        ("POST", "/v1/extract?receipt_id=r0001"),
        ("GET", "/v1/requests"),
    ]
    if queue_has_job:
        expected.append(("GET", "/v1/metrics"))
    assert requests == expected
    ((content_type, png),) = uploads
    assert content_type == "image/png"
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    assert png.endswith(b"IEND\xaeB`\x82")
    result = capsys.readouterr()
    if exit_code == 0:
        assert "Compose smoke passed" in result.out
    else:
        endpoint = "/v1/metrics" if queue_has_job else "/v1/requests"
        assert endpoint in result.err
