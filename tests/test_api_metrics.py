from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from vireceipt.eval.io import Prediction


def _client(store=None):
    testclient = pytest.importorskip("fastapi.testclient")
    from vireceipt.api import create_app

    def unexpected_extraction(image):
        pytest.fail("metrics must not invoke the extractor")

    return testclient.TestClient(create_app(unexpected_extraction, store=store))


def test_aggregate_counts_rows_and_uses_nearest_rank_percentiles():
    from vireceipt.request_store import summarize_requests

    rows = [
        (
            "corrected",
            {
                "decision": "review",
                "schema_valid": False,
                "latency_ms": 20,
                "verification_issues": [{"severity": "error"}, {"severity": "error"}],
            },
        ),
        (
            "review",
            {
                "decision": "accept",
                "schema_valid": True,
                "latency_ms": 70,
                "verification_issues": [{"severity": "warning"}],
            },
        ),
        ("review", {"decision": "review", "latency_ms": 5}),
        ("review", {"latency_ms": 10}),
        ("review", {"latency_ms": True, "verification_issues": None}),
    ]
    assert summarize_requests(rows) == {
        "total": 5,
        "by_status": {"review": 4, "corrected": 1},
        "by_decision": {"review": 2, "accept": 1},
        "schema_invalid": 1,
        "with_error_issues": 1,
        "latency_ms": {"p50": 10, "p95": 70},
    }


@pytest.mark.parametrize("rows", [[], [("review", {"decision": "review", "latency_ms": None})]])
def test_latency_percentiles_are_null_without_measurements(rows):
    from vireceipt.request_store import summarize_requests

    metrics = summarize_requests(rows)
    assert metrics["total"] == len(rows)
    assert metrics["latency_ms"] == {"p50": None, "p95": None}


@pytest.mark.parametrize(
    "query,expected",
    [
        (None, None),
        ("2026-11-18", "2026-11-18T00:00:00+00:00"),
        ("2026-11-18T07:30:00+07:00", "2026-11-18T00:30:00+00:00"),
    ],
)
def test_metrics_endpoint_reports_window_and_passes_since_to_store(query, expected):
    calls = []

    def metrics(*, since):
        calls.append(since)
        return {
            "total": 0,
            "by_status": {},
            "by_decision": {},
            "schema_invalid": 0,
            "with_error_issues": 0,
            "latency_ms": {"p50": None, "p95": None},
        }

    with _client(SimpleNamespace(metrics=metrics)) as client:
        response = client.get("/v1/metrics", params={} if query is None else {"since": query})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["window"] == {"since": expected}
    assert response.json()["total"] == 0
    assert calls == [datetime.fromisoformat(expected) if expected else None]


@pytest.mark.parametrize("query", ["yesterday", "1760000000", "2026-11-18x07:30:00", ""])
def test_invalid_since_is_rejected_before_storage(query):
    def forbidden(*args, **kwargs):
        pytest.fail("invalid since reached storage")

    with _client(SimpleNamespace(metrics=forbidden)) as client:
        assert client.get("/v1/metrics", params={"since": query}).status_code == 422


@pytest.mark.parametrize("configured", [False, True])
def test_metrics_returns_sanitized_storage_unavailable(configured):
    def unavailable(*args, **kwargs):
        raise RuntimeError("private database error")

    with _client(SimpleNamespace(metrics=unavailable) if configured else None) as client:
        response = client.get("/v1/metrics")
    assert response.status_code == 503
    assert response.json() == {"detail": "storage_unavailable"}


def test_metrics_reads_saved_snapshots_and_filters_on_creation(api_repository):
    from vireceipt.database import connection

    store, ids, _ = api_repository
    ids.append(store.save(Prediction("r0001", None, decision="review"), "image/png", b"image"))
    prediction = Prediction(
        "r0002",
        "raw\x00output",
        decision="review",
        latency_ms=9.25,
        extra={"schema_valid": False, "verification_issues": [{"severity": "error"}]},
    )
    ids.append(store.save(prediction, "image/png", b"image"))
    boundary = datetime(2099, 11, 18, tzinfo=UTC)
    with connection(store.config) as conn:
        conn.cursor().execute(
            "UPDATE vireceipt_requests SET created_at = %s, status = 'corrected', "
            "correction = '{}'::json WHERE job_id = %s::uuid",
            (boundary, ids[1]),
        )
    with _client(store) as client:
        response = client.get("/v1/metrics", params={"since": "2099-11-18T00:00:00Z"})
    assert response.status_code == 200
    assert response.json() == {
        "total": 1,
        "by_status": {"corrected": 1},
        "by_decision": {"review": 1},
        "schema_invalid": 1,
        "with_error_issues": 1,
        "latency_ms": {"p50": 9.25, "p95": 9.25},
        "window": {"since": boundary.isoformat()},
    }
