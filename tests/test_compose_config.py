import re
from pathlib import Path

COMPOSE = Path(__file__).resolve().parents[1] / "docker-compose.yml"


def test_compose_waits_for_database_health():
    config = COMPOSE.read_text(encoding="utf-8")
    services = re.search(r"^services:\n((?: +[^\n]*\n)+)", config, re.MULTILINE)
    assert services is not None
    names_and_bodies = re.split(r"^  (\w+):\n", services[1], flags=re.MULTILINE)
    service = dict(zip(names_and_bodies[1::2], names_and_bodies[2::2], strict=True))
    assert re.search(r"^    healthcheck:\n      test: .+pg_isready", service["db"], re.MULTILINE)
    assert "    depends_on:\n      db:\n        condition: service_healthy\n" in service["api"]
