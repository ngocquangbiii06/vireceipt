import re
from pathlib import Path

import pytest

COMPOSE = Path(__file__).resolve().parents[1] / "docker-compose.yml"


@pytest.fixture
def compose_services():
    config = COMPOSE.read_text(encoding="utf-8")
    services = re.search(r"^services:\n((?: +[^\n]*\n)+)", config, re.MULTILINE)
    assert services is not None
    names_and_bodies = re.split(r"^  ([\w-]+):(?: &[\w-]+)?\n", services[1], flags=re.MULTILINE)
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


def test_compose_n8n_is_opt_in_and_uses_the_internal_threshold_api(compose_services):
    n8n = compose_services.get("n8n", "")
    assert "    profiles: [automation]\n" in n8n
    assert "    image: n8nio/n8n:2.48.5\n" in n8n
    assert '      - "127.0.0.1:${VIRECEIPT_N8N_PORT:-5678}:5678"\n' in n8n
    assert '      N8N_BLOCK_ENV_ACCESS_IN_NODE: "false"\n' in n8n
    assert '      N8N_DIAGNOSTICS_ENABLED: "false"\n' in n8n
    assert '      N8N_PERSONALIZATION_ENABLED: "false"\n' in n8n
    assert "      VIRECEIPT_API_URL: http://api-automation:8000\n" in n8n
    assert "      api-automation:\n        condition: service_healthy\n" in n8n
    assert '    entrypoint: ["/bin/sh", "/workflows/start.sh"]\n' in n8n
    assert "      - ./integrations/n8n:/workflows:ro\n" in n8n
    assert "      - n8n-data:/home/node/.n8n\n" in n8n

    api = compose_services["api"]
    automation_api = compose_services["api-automation"]
    assert "    profiles:" not in api and "VIRECEIPT_THRESHOLD_REPORT" not in api
    assert "    profiles: [automation]\n" in automation_api
    # No public API port. The review UI shares this network namespace, so its port is published here.
    assert "VIRECEIPT_API_PORT" not in automation_api
    assert '      - "127.0.0.1:${VIRECEIPT_REVIEW_PORT:-8501}:8501"\n' in automation_api
    assert "      VIRECEIPT_THRESHOLD_REPORT: /demo/threshold.synthetic.json\n" in automation_api
    assert "      - ./examples/threshold.synthetic.json:/demo/threshold.synthetic.json:ro\n" in (
        automation_api
    )


def test_compose_review_is_opt_in_and_connects_to_the_healthy_automation_api(compose_services):
    review = compose_services.get("review", "")
    assert "    profiles: [automation]\n" in review
    # The review client only accepts a loopback API URL, so it joins api-automation's network.
    assert '    network_mode: "service:api-automation"\n' in review
    assert "    ports:" not in review
    assert "    depends_on:\n      api-automation:\n        condition: service_healthy\n" in review
    assert "      target: review\n" in review
    assert "      - src/vireceipt/api_review_app.py\n" in review
    for argument in (
        "streamlit",
        "run",
        "--server.address=0.0.0.0",
        "--server.headless=true",
        "--browser.gatherUsageStats=false",
    ):
        assert f"      - {argument}\n" in review
    assert '      - "--"\n      - --api\n      - http://127.0.0.1:8000\n' in review
    assert re.search(
        r"^    healthcheck:\n      test: \[CMD, python, -c, .*urllib\.request.*"
        r"http://127\.0\.0\.1:8501/_stcore/health",
        review,
        re.MULTILINE,
    )
