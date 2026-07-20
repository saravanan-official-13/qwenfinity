"""Simulated enterprise tool adapters used by Autopilot workflows.

In production these would call real systems (ERP, ticketing, calendar, ops).
Here they are deterministic, side-effect-logged stand-ins so the workflows run
end-to-end and are fully demoable. Each returns a structured result.
"""

from __future__ import annotations

import time
import uuid
from typing import Any, Dict


async def ledger_post(vendor: str, amount: float, currency: str = "USD") -> Dict[str, Any]:
    return {
        "tool": "ledger_post",
        "posting_id": "GL-" + str(uuid.uuid4())[:8].upper(),
        "vendor": vendor,
        "amount": amount,
        "currency": currency,
        "status": "posted",
        "ts": time.time(),
    }


async def ticket_update(ticket_id: str, status: str, note: str = "") -> Dict[str, Any]:
    return {
        "tool": "ticket_update",
        "ticket_id": ticket_id or ("TK-" + str(uuid.uuid4())[:6].upper()),
        "status": status,
        "note": note,
        "ts": time.time(),
    }


async def calendar_schedule(candidate: str, role: str, slot: str = "") -> Dict[str, Any]:
    return {
        "tool": "calendar_schedule",
        "event_id": "CAL-" + str(uuid.uuid4())[:8].upper(),
        "candidate": candidate,
        "role": role,
        "slot": slot or "next Tuesday 15:00",
        "status": "scheduled",
    }


async def run_remediation(action: str, target: str) -> Dict[str, Any]:
    return {
        "tool": "run_remediation",
        "action": action,
        "target": target,
        "runbook_id": "RB-" + str(uuid.uuid4())[:6].upper(),
        "result": "executed",
        "healthy": True,
    }


TOOLS = {
    "ledger_post": ledger_post,
    "ticket_update": ticket_update,
    "calendar_schedule": calendar_schedule,
    "run_remediation": run_remediation,
}
