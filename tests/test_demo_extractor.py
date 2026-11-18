from datetime import date

import pytest

from vireceipt.verify import verify_receipt


def test_demo_extractor_returns_fixed_valid_receipt(tmp_path):
    from vireceipt.demo_extractor import extract

    first = extract(tmp_path / "first.png")
    second = extract(tmp_path / "second.jpg")
    assert first == second
    assert first.receipt["seller"]["name"] == "synthetic_demo"
    report = verify_receipt(first.receipt, today=date(2026, 11, 18))
    assert report.schema_valid
    assert not any(issue.severity == "error" for issue in report.issues)


def test_demo_app_serves_synthetic_prediction(api_png, monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from vireceipt.demo_extractor import create_demo_app

    monkeypatch.delenv("VIRECEIPT_DEMO_DB_PASSWORD", raising=False)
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
