import re
from pathlib import Path

import pytest

COMPOSE = Path(__file__).resolve().parents[1] / "docker-compose.yml"


@pytest.fixture
def compose_services():
    config = COMPOSE.read_text(encoding="utf-8")
    services = re.search(r"^services:\n((?: +[^\n]*\n)+)", config, re.MULTILINE)
    assert services is not None
    names_and_bodies = re.split(r"^  (\w+):\n", services[1], flags=re.MULTILINE)
    return dict(zip(names_and_bodies[1::2], names_and_bodies[2::2], strict=True))


def test_compose_waits_for_database_health(compose_services):
    db = compose_services["db"]
    api = compose_services["api"]
    assert re.search(r"^    healthcheck:\n      test: .+pg_isready", db, re.MULTILINE)
    assert "    depends_on:\n      db:\n        condition: service_healthy\n" in api


def test_compose_api_publishes_configurable_loopback_port(compose_services):
    api = compose_services["api"]
    assert '    ports:\n      - "127.0.0.1:${VIRECEIPT_API_PORT:-8000}:8000"\n' in api
    assert "    ports:" not in compose_services["db"]
    assert "    network_mode:" not in api
    assert "      VIRECEIPT_DEMO_DB_HOST: db\n" in api


def test_compose_api_probes_health_endpoint(compose_services):
    assert re.search(
        r"^    healthcheck:\n      test: \[CMD, python, -c, .*urllib\.request.*"
        r"http://127\.0\.0\.1:8000/healthz",
        compose_services["api"],
        re.MULTILINE,
    )
