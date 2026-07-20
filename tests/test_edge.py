"""Edge: privacy redaction, edge-cloud orchestration, offline degradation."""

import pytest

from qwenfinity.edge import mesh
from qwenfinity.edge.privacy import redact_observation, redact_text


def test_redact_text_removes_pii():
    txt = "Contact Mr. John Doe at john@acme.com or 555-233-9910, badge EMP-4471."
    clean, counts = redact_text(txt)
    assert "john@acme.com" not in clean
    assert "[EMAIL]" in clean
    assert counts.get("email") == 1
    assert counts.get("phone", 0) >= 1


def test_redact_observation_flags_faces():
    obs = redact_observation({"text": "worker with no helmet", "contains_people": True})
    assert obs["_privacy"]["image_pii"] is True
    assert obs["_privacy"]["redacted"] is True


@pytest.mark.asyncio
async def test_offline_device_uses_local_engine_no_cloud():
    r = await mesh.perceive("drone-02", {"text": "corrosion and a hairline crack on the weld seam"}, link="offline")
    assert r["used_cloud"] is False
    assert "local" in r["path"]
    assert r["decision"]["action"] == "open_workorder"


@pytest.mark.asyncio
async def test_online_device_uses_cloud_plane():
    r = await mesh.perceive("bldg-05", {"text": "CO2 1180ppm, air stuffy"}, link="online")
    assert r["used_cloud"] is True
    assert r["action_executed"]


@pytest.mark.asyncio
async def test_sweep_mixes_paths_and_redacts():
    res = await mesh.sweep(mesh.scenarios())
    assert res["count"] == 4
    assert res["local_calls"] >= 1  # offline device
    assert res["cloud_calls"] >= 1  # online device
    assert any(r["privacy"].get("redacted") for r in res["results"])


@pytest.mark.asyncio
async def test_critical_finding_escalates_to_autopilot():
    r = await mesh.perceive("cam-01", {"text": "Worker with no helmet near moving machinery", "contains_people": True}, link="online")
    assert r.get("escalation") and r["escalation"]["workflow"] == "alert_to_remediation"


@pytest.mark.asyncio
async def test_offline_finding_queues_then_syncs():
    r = await mesh.perceive("drone-02", {"text": "hairline crack and corrosion on the weld seam"}, link="offline")
    assert r["queued_offline"] is True and r["used_cloud"] is False
    assert mesh.queue_status()["pending"] >= 1
    synced = await mesh.sync()
    assert synced["synced"] >= 1
    assert mesh.queue_status()["pending"] == 0
