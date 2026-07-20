"""API: end-to-end through the FastAPI app with the TestClient."""

import httpx
import pytest
from fastapi.testclient import TestClient

from qwenfinity.api.app import app

client = TestClient(app)


def test_health_and_index():
    assert client.get("/api/health").json()["status"] == "ok"
    assert client.get("/api").json()["service"] == "QWENFINITY"


def test_alibaba_cloud_proof_endpoint():
    p = client.get("/api/proof/alibaba-cloud").json()
    assert "dashscope" in p["provider"].lower()
    assert len(p["services_used"]) >= 5


def test_cortex_roundtrip():
    client.post("/api/cortex/remember", json={"text": "Globex invoices escalate to Finance", "scope": "team:finance", "importance": 0.7})
    r = client.post("/api/cortex/recall", json={"query": "vendor invoice escalation", "top_k": 3, "scopes": ["team:finance", "org"]})
    assert r.status_code == 200
    assert r.json()["results"]


def test_senate_endpoint():
    r = client.post("/api/senate/deliberate", json={"topic": "Adopt a four-day week?", "rounds": 1})
    assert r.status_code == 200
    assert r.json()["consensus"]["decision"]


@pytest.mark.asyncio
async def test_autopilot_pause_resume_over_http():
    # Uses one event loop for both requests (via ASGI transport) so the workflow
    # coroutine can genuinely suspend at the human checkpoint and resume — exactly
    # how the single-loop uvicorn server behaves in production.
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as ac:
        started = (await ac.post("/api/autopilot/start", json={
            "workflow": "invoice_to_payment",
            "inputs": {"text": "Invoice INV-9 from Globex for USD 4,200.00"},
        })).json()
        assert started["status"] == "paused"
        done = (await ac.post("/api/autopilot/resume", json={
            "run_id": started["id"], "decision": {"decision": "approve"},
        })).json()
        assert done["status"] == "completed"


def test_studio_endpoint():
    r = client.post("/api/studio/produce", json={"brief": "engineer saves an outage", "scenes": 2, "budget_tokens": 8000})
    assert r.status_code == 200
    assert r.json()["budget"]["within_budget"]


def test_edge_sweep_endpoint():
    r = client.post("/api/edge/sweep", json={})
    assert r.status_code == 200
    assert r.json()["count"] == 4


def test_telemetry_endpoint():
    client.post("/api/chat", json={"prompt": "hello"})
    assert client.get("/api/telemetry").json()["summary"]["calls_total"] >= 1


def test_dashboard_served():
    r = client.get("/")
    assert r.status_code == 200
    assert "QWENFINITY" in r.text
