"""QWENFINITY Guardian — the responsibility & cost layer over the whole suite.

Two cross-cutting governors that make the suite production-defensible:

  * **RAI gate** — every orchestrator goal (and any risky text) passes a Qwen
    moderation check before agents act; unsafe intents are refused with a reason.
  * **Token/cost governor** — reads live gateway telemetry, estimates spend against
    a session budget, and reports ok / warn / over so the suite can throttle or
    degrade to cheaper providers before it overspends.

Both reuse the existing gateway + telemetry, so they work offline and live.
"""

from __future__ import annotations

import os
from typing import Any, Dict

from ..common.telemetry import telemetry
from ..gateway import gateway

# Rough blended price per 1M tokens (USD), order-of-magnitude for governance only.
BLENDED_USD_PER_1M = float(os.getenv("QWENFINITY_BLENDED_USD_PER_1M", "1.20"))
SESSION_BUDGET_USD = float(os.getenv("QWENFINITY_SESSION_BUDGET_USD", "5.00"))


class Guardian:
    async def check(self, text: str, *, module: str = "guardian") -> Dict[str, Any]:
        """RAI moderation gate. Returns allow/deny with reason."""
        res = await gateway.moderate(text, module=module)
        flagged = bool(res.flagged)
        cats = [k for k, v in (res.categories or {}).items() if v]
        return {
            "allowed": not flagged,
            "flagged": flagged,
            "categories": cats,
            "provider": res.provider,
            "model": res.model,
            "reason": (f"Blocked: {', '.join(cats) or 'policy violation'}" if flagged
                       else "Passed responsible-AI checks."),
        }

    def governor(self, *, budget_usd: float = SESSION_BUDGET_USD) -> Dict[str, Any]:
        """Token/cost governor over the live telemetry window."""
        s = telemetry.summary()
        tokens = int(s.get("tokens_total", 0))
        est_cost = round(tokens / 1_000_000.0 * BLENDED_USD_PER_1M, 4)
        util = round(100.0 * est_cost / max(1e-9, budget_usd), 1)
        status = "ok" if util < 70 else ("warn" if util < 100 else "over")
        return {
            "tokens_total": tokens,
            "calls_total": s.get("calls_total", 0),
            "est_cost_usd": est_cost,
            "budget_usd": budget_usd,
            "utilization_pct": util,
            "status": status,
            "blended_usd_per_1m": BLENDED_USD_PER_1M,
            "fallbacks_total": s.get("fallbacks_total", 0),
            "recommendation": (
                "Within budget." if status == "ok" else
                "Approaching budget; prefer cheaper models / cache." if status == "warn" else
                "Over budget; degrade to offline/cheaper providers now."
            ),
        }

    def snapshot(self) -> Dict[str, Any]:
        return {"governor": self.governor()}


guardian = Guardian()
