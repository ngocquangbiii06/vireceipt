from datetime import date
from pathlib import Path

import pytest

from vireceipt.verify import verify_receipt

SYNTHETIC_THRESHOLD = Path(__file__).resolve().parents[1] / "examples/threshold.synthetic.json"


def test_demo_extractor_returns_fixed_valid_receipt(tmp_path):
    from vireceipt.demo_extractor import extract

    first = extract(tmp_path / "first.png")
    second = extract(tmp_path / "second.jpg")
    assert first == second
    assert first.receipt["seller"]["name"] == "synthetic_demo"
    report = verify_receipt(first.receipt, today=date(2026, 11, 18))
    assert report.schema_valid
    assert not any(issue.severity == "error" for issue in report.issues)


@pytest.mark.parametrize(("filename", "confidence"), [("r0002.png", 0.9), ("r0001.jpg", 0.5)])
def test_demo_extractor_uses_filename_for_confidence(tmp_path, filename, confidence):
    from vireceipt.demo_extractor import extract

    assert extract(tmp_path / filename).confidence == confidence


def test_demo_app_serves_synthetic_prediction(api_png, monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from vireceipt.demo_extractor import create_demo_app

    monkeypatch.delenv("VIRECEIPT_DEMO_DB_PASSWORD", raising=False)
    monkeypatch.delenv("VIRECEIPT_DATABASE_URL", raising=False)
    monkeypatch.delenv("VIRECEIPT_THRESHOLD_REPORT", raising=False)
    with TestClient(create_demo_app()) as client:
        response = client.post(
            "/v1/extract",
            params={"receipt_id": "r0001"},
            content=api_png,
            headers={"Content-Type": "image/png"},
        )
    assert response.status_code == 200
    body = response.json()
    assert body["receipt"]["seller"]["name"] == "synthetic_demo"
    assert body["schema_valid"] and body["decision"] == "review"
    assert body["decision_reason"] == "no_threshold"


def test_demo_app_applies_synthetic_threshold_by_receipt_id(api_png, monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from vireceipt.demo_extractor import create_demo_app

    monkeypatch.delenv("VIRECEIPT_DEMO_DB_PASSWORD", raising=False)
    monkeypatch.delenv("VIRECEIPT_DATABASE_URL", raising=False)
    monkeypatch.setenv("VIRECEIPT_THRESHOLD_REPORT", str(SYNTHETIC_THRESHOLD))
    with TestClient(create_demo_app()) as client:
        for receipt_id, confidence, decision, reason in (
            ("r0002", 0.9, "accept", "accepted"),
            ("r0001", 0.5, "review", "below_threshold"),
        ):
            response = client.post(
                "/v1/extract",
                params={"receipt_id": receipt_id},
                content=api_png,
                headers={"Content-Type": "image/png"},
            )
            assert response.status_code == 200
            body = response.json()
            assert body["threshold"] == 0.8
            assert (body["confidence"], body["decision"], body["decision_reason"]) == (
                confidence,
                decision,
                reason,
            )


@pytest.mark.parametrize(
    ("configured_host", "expected_host", "uses_tls"),
    [(None, "127.0.0.1", False), ("db", "db", False), ("remote.example", "remote.example", True)],
)
def test_demo_app_configures_database_transport(
    monkeypatch, configured_host, expected_host, uses_tls
):
    pytest.importorskip("fastapi")

    from vireceipt import database
    from vireceipt.demo_extractor import create_demo_app

    monkeypatch.setenv("VIRECEIPT_DEMO_DB_PASSWORD", "demo-password")
    if configured_host is None:
        monkeypatch.delenv("VIRECEIPT_DEMO_DB_HOST", raising=False)
    else:
        monkeypatch.setenv("VIRECEIPT_DEMO_DB_HOST", configured_host)
    initialized = []
    monkeypatch.setattr(database, "init_database", initialized.append)

    create_demo_app()

    (config,) = initialized
    assert config.host == expected_host
    tls = config.ssl_context()
    if uses_tls:
        assert tls.check_hostname
    else:
        assert tls is False
