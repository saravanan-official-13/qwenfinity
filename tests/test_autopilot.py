"""Autopilot: human-in-the-loop pause/resume, auto-approve threshold, audit trail."""

import pytest

from qwenfinity.autopilot import autopilot


@pytest.mark.asyncio
async def test_high_value_invoice_pauses_then_completes_on_approval():
    snap = await autopilot.start("invoice_to_payment", {"text": "Invoice INV-77 from Globex for USD 4,200.00 net-30"})
    assert snap["status"] == "paused"
    assert snap["checkpoint"]["title"] == "Approve invoice payment"
    done = await autopilot.resume(snap["id"], {"decision": "approve"})
    assert done["status"] == "completed"
    assert done["result"]["outcome"] == "paid"
    assert done["result"]["posting"]["posting_id"].startswith("GL-")


@pytest.mark.asyncio
async def test_high_value_invoice_rejected():
    snap = await autopilot.start("invoice_to_payment", {"text": "Invoice from Vendor for USD 9,999.00"})
    done = await autopilot.resume(snap["id"], {"decision": "reject"})
    assert done["status"] == "completed"
    assert done["result"]["outcome"] == "rejected"


@pytest.mark.asyncio
async def test_low_value_invoice_auto_approves_without_pause():
    snap = await autopilot.start("invoice_to_payment", {"text": "Invoice from Vendor for USD 42.00"})
    assert snap["status"] == "completed"
    assert snap["result"]["outcome"] == "paid"


@pytest.mark.asyncio
async def test_alert_workflow_pauses_and_remediates():
    snap = await autopilot.start("alert_to_remediation", {"text": "[SEV-2] svc-checkout p99 4200ms error 12%"})
    assert snap["status"] == "paused"
    done = await autopilot.resume(snap["id"], {"decision": "approve"})
    assert done["result"]["outcome"] == "remediated"


@pytest.mark.asyncio
async def test_audit_trail_and_catalog():
    assert {w["key"] for w in autopilot.catalog()} == {
        "invoice_to_payment", "alert_to_remediation", "resume_to_interview",
        "inquiry_to_quote", "procure_to_order",
    }
    snap = await autopilot.start("inquiry_to_quote", {"text": "300-person fintech needs SSO for 250 seats"})
    steps = {a["step"] for a in snap["audit"]}
    assert "human-approval" in steps


@pytest.mark.asyncio
async def test_ambiguity_gate_asks_clarification():
    # Invoice with no readable amount -> clarification (not a guess).
    snap = await autopilot.start("invoice_to_payment", {"text": "Invoice from Globex Corp, net-30, thanks"})
    assert snap["status"] == "paused"
    assert snap["checkpoint"]["kind"] == "clarification"
    done = await autopilot.resume(snap["id"], {"amount": 250})
    # 250 is under the auto-approve limit so it should complete straight away.
    assert done["status"] == "completed"
    assert done["result"]["outcome"] == "paid"


@pytest.mark.asyncio
async def test_procurement_workflow_clarifies_then_orders():
    snap = await autopilot.start("procure_to_order", {"text": "Order 40 Figma seats for design. Unsure of vendor or budget code."})
    assert snap["status"] == "paused"
    assert snap["checkpoint"]["kind"] == "clarification"
    done = await autopilot.resume(snap["id"], {"vendor": "Figma Inc", "budget_code": "CC-204"})
    assert done["status"] in ("completed", "paused")  # paused only if total >= $5k
