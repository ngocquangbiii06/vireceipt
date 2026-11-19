import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from vireceipt.extraction import ExtractionResult

WORKFLOW = Path(__file__).resolve().parents[1] / "integrations/n8n/receipt-intake.workflow.json"


@pytest.fixture
def workflow() -> dict[str, Any]:
    return json.loads(WORKFLOW.read_text(encoding="utf-8"))


def assert_connections_exist(workflow: dict[str, Any]) -> None:
    names = {node["name"] for node in workflow["nodes"]}
    assert len(names) == len(workflow["nodes"])
    for source, channels in workflow["connections"].items():
        assert source in names, source
        assert channels.keys() == {"main"}
        for connections in channels["main"]:
            for target in connections:
                assert target["node"] in names, target["node"]
                assert target["type"] == "main" and target["index"] == 0


def assert_intake_routes(workflow: dict[str, Any]) -> None:
    assert_connections_exist(workflow)
    nodes = {node["name"]: node for node in workflow["nodes"]}
    (webhook,) = [node for node in nodes.values() if node["type"] == "n8n-nodes-base.webhook"]
    assert webhook["parameters"]["httpMethod"] == "POST"
    assert webhook["parameters"]["responseMode"] == "responseNode"
    assert webhook["parameters"]["options"]["binaryData"] is True
    connections = workflow["connections"]

    def destination(name: str, output: int = 0) -> str:
        outputs = connections.get(name, {}).get("main", [])
        assert output < len(outputs) and len(outputs[output]) == 1, f"{name} output {output}"
        return outputs[output][0]["node"]

    request = destination(webhook["name"])
    assert nodes[request]["type"] == "n8n-nodes-base.httpRequest"
    attention = destination(request)
    assert nodes[attention]["type"] == "n8n-nodes-base.if"
    decision = destination(attention, 1)
    assert nodes[decision]["type"] == "n8n-nodes-base.if"
    (condition,) = nodes[decision]["parameters"]["conditions"]["conditions"]
    assert "$json.body?.decision === 'accept'" in condition["leftValue"]
    assert condition["operator"]["operation"] == "true"

    routes = {
        "needs_attention": destination(attention),
        "auto_accepted": destination(decision),
        "queued_for_review": destination(decision, 1),
    }
    responses = {
        name for name, node in nodes.items() if node["type"] == "n8n-nodes-base.respondToWebhook"
    }
    assert len(responses) == 3 and responses == set(routes.values())
    for route, name in routes.items():
        response = nodes[name]["parameters"]["responseBody"]
        assert f"route: '{route}'" in response
        assert "decision_reason: $json.body?.decision_reason ?? null" in response
        assert name not in connections


def test_workflow_routes_to_three_webhook_responses(workflow):
    assert_intake_routes(workflow)


def test_startup_retries_publication_with_the_same_workflow_id(tmp_path, workflow):
    shell = shutil.which("sh")
    if shell is None or shutil.which("node") is None:
        pytest.skip("n8n startup test requires sh and Node.js")

    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    fake_n8n = fake_bin / "n8n"
    fake_n8n.write_text(
        """#!/bin/sh
set -eu
case "$1" in
  import:workflow)
    node -p 'JSON.parse(require("node:fs").readFileSync(process.argv[1], "utf8")).id' \
      "${2#--input=}" >> calls ;;
  publish:workflow)
    printf '%s\\n' "${2#--id=}" >> calls
    test -f allow-publish || exit 23 ;;
  start) echo start >> calls ;;
  *) exit 1 ;;
esac
""",
        encoding="utf-8",
        newline="\n",
    )
    fake_n8n.chmod(0o755)
    command = [
        shell,
        "-c",
        'export HOME="$PWD" PATH="$PWD/bin:$PATH"; exec sh "$1"',
        "test-startup",
        WORKFLOW.with_name("start.sh").as_posix(),
    ]
    assert subprocess.run(command, cwd=tmp_path, check=False, timeout=15).returncode == 23
    (tmp_path / "allow-publish").touch()
    for _ in range(2):
        subprocess.run(command, cwd=tmp_path, check=True, timeout=15)

    first_import, first_publish, retry_import, retry_publish, *starts = (
        (tmp_path / "calls").read_text(encoding="utf-8").splitlines()
    )
    assert first_import
    assert first_import == first_publish == retry_import == retry_publish == workflow["id"]
    assert starts == ["start", "start"]


def test_connection_check_rejects_disconnected_branch(workflow):
    workflow["connections"]["Auto-accept?"]["main"][0] = []
    with pytest.raises(AssertionError, match=r"Auto-accept\? output 0"):
        assert_intake_routes(workflow)


def test_connection_check_rejects_dangling_node(workflow):
    source = next(iter(workflow["connections"].values()))
    source["main"][0][0]["node"] = "Missing node"
    with pytest.raises(AssertionError, match="Missing node"):
        assert_connections_exist(workflow)


def test_http_request_matches_registered_extraction_route(workflow, receipt, monkeypatch):
    pytest.importorskip("fastapi")
    from vireceipt.api import create_app

    monkeypatch.delenv("VIRECEIPT_DATABASE_URL", raising=False)
    monkeypatch.delenv("VIRECEIPT_THRESHOLD_REPORT", raising=False)
    (request,) = [
        node["parameters"]
        for node in workflow["nodes"]
        if node["type"] == "n8n-nodes-base.httpRequest"
    ]
    base = "={{$env.VIRECEIPT_API_URL}}"
    assert request["url"].startswith(base)
    path = request["url"].removeprefix(base)
    assert path == "/v1/extract"
    app = create_app(lambda _: ExtractionResult(receipt))
    operation = app.openapi()["paths"][path][request["method"].lower()]
    assert any(p["name"] == "receipt_id" and p["in"] == "query" for p in operation["parameters"])
    assert request["sendQuery"] is True
    assert request["queryParameters"]["parameters"] == [
        {"name": "receipt_id", "value": "={{ $json.query.receipt_id }}"}
    ]
    assert request["sendBody"] is True
    assert request["contentType"] == "binaryData" and request["inputDataFieldName"] == "data"
    assert request["options"]["response"]["response"]["fullResponse"] is True
    assert request["options"]["response"]["response"]["neverError"] is True
