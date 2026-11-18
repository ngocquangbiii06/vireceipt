import json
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
        for outputs in channels.values():
            for connections in outputs:
                for target in connections:
                    assert target["node"] in names, target["node"]


def test_workflow_routes_to_two_webhook_responses(workflow):
    assert_connections_exist(workflow)
    nodes = {node["name"]: node for node in workflow["nodes"]}
    (webhook,) = [node for node in nodes.values() if node["type"] == "n8n-nodes-base.webhook"]
    assert webhook["parameters"]["httpMethod"] == "POST"
    assert webhook["parameters"]["responseMode"] == "responseNode"
    assert webhook["parameters"]["options"]["binaryData"] is True
    connections = workflow["connections"]

    def destination(name: str, output: int = 0) -> str:
        (edge,) = connections[name]["main"][output]
        return edge["node"]

    request = destination(webhook["name"])
    assert nodes[request]["type"] == "n8n-nodes-base.httpRequest"
    branch = destination(request)
    assert nodes[branch]["type"] == "n8n-nodes-base.if"
    for index, route in enumerate(("needs_attention", "queued_for_review")):
        response = nodes[destination(branch, index)]
        assert response["type"] == "n8n-nodes-base.respondToWebhook"
        assert route in response["parameters"]["responseBody"]


def test_connection_check_rejects_dangling_node(workflow):
    source = next(iter(workflow["connections"].values()))
    source["main"][0][0]["node"] = "Missing node"
    with pytest.raises(AssertionError, match="Missing node"):
        assert_connections_exist(workflow)


def test_http_request_matches_registered_extraction_route(workflow, receipt, monkeypatch):
    pytest.importorskip("fastapi")
    from vireceipt.api import create_app

    monkeypatch.delenv("VIRECEIPT_DATABASE_URL", raising=False)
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
