"""QWENFINITY Orchestrator — the conductor that turns one goal into a multi-agent workflow.

The five track agents (Cortex, Senate, Autopilot, Studio, Edge) stay independent.
The Orchestrator sits above them: it reads a natural-language enterprise goal, uses
the Qwen model plane to *plan* which agents to engage and in what order, executes
each step while threading context forward, and synthesizes one answer — leaving a
full trace of which organ did what and which Qwen model served each call.

This is the assistive layer that makes QWENFINITY feel like one assistant instead of five
tools, and it doubles as a live demonstration of Agent-Society-style orchestration
across the whole suite.
"""

from __future__ import annotations

import re
import time
import uuid
from typing import Any, Dict, List, Optional

from ..autopilot import autopilot
from ..autopilot.engine import WORKFLOWS
from ..cortex import cortex
from ..edge import mesh
from ..gateway import gateway
from ..senate import senate
from ..studio import studio

# Catalogue the agents the planner may call. Keep descriptions crisp — the planner
# reads these to route.
AGENTS: Dict[str, str] = {
    "cortex": "Recall relevant organizational memory (past decisions, vendors, policies, incidents).",
    "senate": "Convene specialist agents to debate and decide a question, with a consensus.",
    "autopilot": "Execute a business workflow (invoice→payment, alert→remediation, resume→interview, inquiry→quote) with human approval on risky steps.",
    "studio": "Produce a short video (script→storyboard→video→narration) from a brief.",
    "edge": "Perceive the physical/edge fleet (safety cameras, sensors, drones) and act on what it sees.",
}
AGENT_ORDER = ["cortex", "senate", "autopilot", "studio", "edge"]


# --------------------------------------------------------------------------- #
# Curated playbooks (common assistive use cases, one click each)
# --------------------------------------------------------------------------- #
PLAYBOOKS: List[Dict[str, Any]] = [
    {
        # Flagship: one goal that fires the whole nervous system, end to end.
        "key": "full_sweep",
        "title": "End-to-end (all 5 pipelines)",
        "goal": (
            "A sensor flagged a production outage during our launch week. Assess the edge fleet, "
            "recall the incident history, decide the fix, execute the remediation, and produce a "
            "customer-facing status-update video."
        ),
        "icon": "bolt",
        "agents": ["edge", "cortex", "senate", "autopilot", "studio"],
    },
    {
        "key": "incident_response",
        "title": "Live incident war-room",
        "goal": "A checkout service alarm just fired. Assess the edge fleet, recall the runbook, decide a remediation, and act on it.",
        "icon": "alert",
        "agents": ["edge", "cortex", "senate", "autopilot"],
    },
    {
        "key": "factory_safety",
        "title": "Factory-floor safety",
        "goal": "A safety camera on the packaging line flagged a hazard near a robot arm. Assess the fleet, recall the safety SOP, decide the response, and dispatch remediation.",
        "icon": "radio",
        "agents": ["edge", "cortex", "senate", "autopilot"],
    },
    {
        "key": "churn_rescue",
        "title": "Churn rescue",
        "goal": "Our top account is at risk of churning. Recall their history, decide a retention offer, prepare the quote, and produce a short personalized win-back video.",
        "icon": "brain",
        "agents": ["cortex", "senate", "autopilot", "studio"],
    },
    {
        "key": "deal_desk",
        "title": "Deal desk → quote",
        "goal": "TechNova wants SSO, audit logs and a 99.9% SLA for 250 seats. Decide our position and prepare a quote.",
        "icon": "handshake",
        "agents": ["cortex", "senate", "autopilot"],
    },
    {
        "key": "vendor_risk",
        "title": "Vendor risk review",
        "goal": "Review whether we should renew the contract with Globex Corp given their history and risk profile.",
        "icon": "shield",
        "agents": ["cortex", "senate"],
    },
    {
        "key": "campaign_launch",
        "title": "Launch campaign + teaser",
        "goal": "Decide the positioning for our new AI feature launch and produce a short teaser video for it.",
        "icon": "film",
        "agents": ["senate", "studio", "cortex"],
    },
]


def _plan_fallback(goal: str) -> Dict[str, Any]:
    """Deterministic keyword router used when the model plane can't plan."""
    g = goal.lower()
    steps: List[Dict[str, str]] = []
    # A vendor/decision goal almost always starts with memory + a decision.
    if any(w in g for w in ("renew", "vendor", "risk", "contract", "should we", "decide", "quote", "deal", "price")):
        steps.append({"agent": "cortex", "task": f"Recall context relevant to: {goal}"})
        steps.append({"agent": "senate", "task": f"Decide: {goal}"})
    if any(w in g for w in ("alarm", "incident", "outage", "sensor", "camera", "device", "edge", "remediat")):
        steps.insert(0, {"agent": "edge", "task": "Assess the fleet for the reported condition."})
        steps.append({"agent": "autopilot", "task": "Run the alert-to-remediation workflow."})
    if any(w in g for w in ("quote", "deal", "inquiry", "seats", "sla", "pricing")):
        steps.append({"agent": "autopilot", "task": f"Generate a quote for: {goal}"})
    if any(w in g for w in ("video", "teaser", "campaign", "launch", "story", "film", "advert", "ad ")):
        steps.append({"agent": "studio", "task": f"Produce a short teaser for: {goal}"})
    if not steps:  # generic assistive default
        steps = [
            {"agent": "cortex", "task": f"Recall anything relevant to: {goal}"},
            {"agent": "senate", "task": f"Decide the best course of action for: {goal}"},
        ]
    # De-dupe while preserving order.
    seen = set()
    uniq = []
    for s in steps:
        if s["agent"] not in seen:
            seen.add(s["agent"])
            uniq.append(s)
    return {"intent": goal[:120], "steps": uniq}


class Orchestrator:
    def catalog(self) -> Dict[str, Any]:
        return {
            "agents": [{"key": k, "description": v} for k, v in AGENTS.items()],
            "playbooks": PLAYBOOKS,
        }

    # ------------------------------ planning --------------------------- #
    async def plan(self, goal: str) -> Dict[str, Any]:
        catalog = "\n".join(f"- {k}: {v}" for k, v in AGENTS.items())
        prompt = (
            f"You are the orchestrator of an enterprise agent suite. Available agents:\n{catalog}\n\n"
            f"Goal: {goal}\n\n"
            "Produce a minimal ordered plan (2-5 steps) of which agents to engage and the task for each. "
            "Use only as many pipelines as the goal truly needs — but a comprehensive goal may use all five. "
            "Order matters: recall memory before deciding; decide before acting; produce media last. "
            'Return JSON: {"intent": str, "steps": [{"agent": one of '
            f'[{", ".join(AGENTS)}]' + ', "task": str}]}'
        )
        data, res = await gateway.chat_json(
            [{"role": "system", "content": "You plan multi-agent enterprise workflows. Be decisive and minimal."},
             {"role": "user", "content": prompt}],
            fallback=lambda: _plan_fallback(goal),
            module="orchestrator",
            use_reasoning=True,
            max_tokens=400,
        )
        steps = []
        if isinstance(data, dict):
            for s in data.get("steps", []) or []:
                agent = str(s.get("agent", "")).strip().lower()
                if agent in AGENTS:
                    steps.append({"agent": agent, "task": str(s.get("task", "")).strip() or goal})
        if not steps:
            data = _plan_fallback(goal)
            steps = data["steps"]
        return {"intent": (data.get("intent") if isinstance(data, dict) else goal) or goal,
                "steps": steps[:5], "planner": {"provider": res.provider, "model": res.model}}

    # ------------------------------ adapters --------------------------- #
    async def _run_cortex(self, task: str, ctx: Dict[str, Any]) -> Dict[str, Any]:
        hits = await cortex.recall(task, scopes=["org", "team:finance", "team:sales", "team:ops", "team:hr"], top_k=4)
        items = [{"text": it.text, "scope": it.scope, "score": round(sc, 3)} for it, sc, _ in hits]
        ctx["memory"] = items
        headline = f"Recalled {len(items)} relevant memories" if items else "No prior memory found"
        detail = items[0]["text"] if items else "The enterprise has no stored context on this yet."
        return {"headline": headline, "detail": detail, "data": {"memories": items},
                "provider": "cortex", "model": "Qwen3-Embedding"}

    async def _run_senate(self, task: str, ctx: Dict[str, Any]) -> Dict[str, Any]:
        context = ""
        if ctx.get("memory"):
            context = "Relevant memory:\n" + "\n".join(f"- {m['text']}" for m in ctx["memory"])
        result = await senate.deliberate(task, context=context, rounds=1, ground_with_memory=True)
        c = result["consensus"]
        ctx["decision"] = c.get("decision", "")
        return {
            "headline": "Consensus reached",
            "detail": c.get("decision", ""),
            "data": {
                "decision": c.get("decision"),
                "confidence": c.get("confidence"),
                "action_items": c.get("action_items", []),
                "coverage_gain_x": result["metrics"]["coverage_gain_x"],
            },
            "provider": result["baseline"]["provider"], "model": result["baseline"]["model"],
        }

    async def _run_autopilot(self, task: str, ctx: Dict[str, Any]) -> Dict[str, Any]:
        # Pick the workflow whose title/keywords best match the task/goal.
        g = (task + " " + ctx.get("goal", "")).lower()
        wf = "inquiry_to_quote"
        if any(w in g for w in ("alarm", "incident", "remediat", "outage", "latency")):
            wf = "alert_to_remediation"
        elif any(w in g for w in ("invoice", "payment", "pay ", "ledger")):
            wf = "invoice_to_payment"
        elif any(w in g for w in ("resume", "candidate", "interview", "hire")):
            wf = "resume_to_interview"
        sample = WORKFLOWS[wf]["sample"]
        inputs = dict(sample)
        # Prefer the real goal text as the workflow input when it is substantive.
        if len(ctx.get("goal", "")) > 40:
            inputs["text"] = ctx["goal"]
        snap = await autopilot.start(wf, inputs)
        status = snap["status"]
        if status == "paused":
            cp = snap.get("checkpoint", {})
            ctx.setdefault("pending_approvals", []).append({"run_id": snap["id"], "title": cp.get("title")})
            return {"headline": f"Prepared '{WORKFLOWS[wf]['title']}', awaiting your approval",
                    "detail": cp.get("summary", ""), "status": "awaiting_approval",
                    "data": {"run_id": snap["id"], "workflow": wf, "checkpoint": cp},
                    "provider": "autopilot", "model": "Qwen3-32B"}
        outcome = (snap.get("result") or {}).get("outcome", "done")
        return {"headline": f"{WORKFLOWS[wf]['title']}: {outcome}",
                "detail": f"Workflow completed autonomously ({outcome}).",
                "data": {"run_id": snap["id"], "workflow": wf, "result": snap.get("result")},
                "provider": "autopilot", "model": "Qwen3-32B"}

    async def _run_studio(self, task: str, ctx: Dict[str, Any]) -> Dict[str, Any]:
        brief = ctx.get("decision") or task or ctx.get("goal", "")
        prod = await studio.produce(brief, scenes=3, budget_tokens=7000, with_video=True, with_narration=True)
        ctx["production_id"] = prod["id"]
        return {
            "headline": f"Produced '{prod['script'].get('title','a short')}' ({prod['planned_scenes']} scenes)",
            "detail": prod["script"].get("logline", ""),
            "data": {"production_id": prod["id"], "storyboard": prod["storyboard"][:3],
                     "narration": {"audio_b64": prod["narration"].get("audio_b64", ""), "mime": prod["narration"].get("mime")},
                     "budget": prod["budget"]},
            "provider": prod["stages"][0]["provider"] if prod["stages"] else "studio",
            "model": prod["stages"][0].get("model", "") if prod["stages"] else "",
        }

    async def _run_edge(self, task: str, ctx: Dict[str, Any]) -> Dict[str, Any]:
        sweep = await mesh.sweep(mesh.scenarios())
        alerts = [r for r in sweep["results"] if r["decision"].get("assessment") not in ("nominal", "", None)]
        ctx["edge_findings"] = [
            {"device": r["device"]["name"], "assessment": r["decision"].get("assessment"), "action": r["action_executed"]}
            for r in alerts
        ]
        top = ctx["edge_findings"][0] if ctx["edge_findings"] else None
        return {
            "headline": f"Swept {sweep['count']} devices, {len(alerts)} need attention",
            "detail": (f"{top['device']}: {top['assessment']} → {top['action']}" if top else "Fleet nominal."),
            "data": {"findings": ctx["edge_findings"], "cloud_calls": sweep["cloud_calls"], "local_calls": sweep["local_calls"]},
            "provider": "edge", "model": "Qwen3-VL",
        }

    _ADAPTERS = {
        "cortex": _run_cortex, "senate": _run_senate, "autopilot": _run_autopilot,
        "studio": _run_studio, "edge": _run_edge,
    }

    # ------------------------------ execution -------------------------- #
    async def run(self, goal: str) -> Dict[str, Any]:
        t0 = time.perf_counter()

        # Guardian RAI gate: refuse unsafe goals before any agent acts.
        from ..guardian import guardian
        gate = await guardian.check(goal, module="orchestrator")
        if not gate["allowed"]:
            return {
                "id": "orch-" + str(uuid.uuid4())[:8],
                "goal": goal, "intent": "blocked by responsible-AI gate",
                "planner": {"provider": gate["provider"], "model": gate["model"]},
                "agents_used": [], "steps": [], "pending_approvals": [],
                "guardian": gate,
                "synthesis": gate["reason"],
                "blocked": True,
                "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
            }

        plan = await self.plan(goal)
        ctx: Dict[str, Any] = {"goal": goal}
        steps_out: List[Dict[str, Any]] = []

        for i, step in enumerate(plan["steps"]):
            agent = step["agent"]
            adapter = self._ADAPTERS.get(agent)
            if adapter is None:
                continue
            s0 = time.perf_counter()
            try:
                res = await adapter(self, step["task"], ctx)
            except Exception as exc:  # noqa: BLE001 - one agent failing must not kill the run
                res = {"headline": f"{agent} step skipped", "detail": f"{type(exc).__name__}: {exc}",
                       "status": "error", "provider": agent, "model": ""}
            res.update({
                "index": i + 1, "agent": agent, "task": step["task"],
                "elapsed_ms": round((time.perf_counter() - s0) * 1000.0, 1),
                "status": res.get("status", "done"),
            })
            steps_out.append(res)

        synthesis = await self._synthesize(goal, steps_out, ctx)

        # The enterprise remembers what its orchestrator concluded.
        try:
            await cortex.remember(f"ORCHESTRATION: '{goal[:80]}' → {synthesis[:160]}",
                                  scope="org", kind="insight", importance=0.6, source="orchestrator")
        except Exception:
            pass

        from ..guardian import guardian
        return {
            "id": "orch-" + str(uuid.uuid4())[:8],
            "goal": goal,
            "intent": plan["intent"],
            "planner": plan["planner"],
            "agents_used": [s["agent"] for s in steps_out],
            "steps": steps_out,
            "synthesis": synthesis,
            "pending_approvals": ctx.get("pending_approvals", []),
            "guardian": {**gate, "governor": guardian.governor()},
            "blocked": False,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        }

    async def _synthesize(self, goal: str, steps: List[Dict[str, Any]], ctx: Dict[str, Any]) -> str:
        digest = "\n".join(f"{s['index']}. {s['agent']}: {s['headline']} — {s['detail']}" for s in steps)
        prompt = (
            f"Goal: {goal}\n\nWhat the agents did:\n{digest}\n\n"
            "In 2-3 sentences, give the executive summary and the recommended next action. Be concrete."
        )
        res = await gateway.chat_text(
            prompt, system="You are the chief of staff summarizing a multi-agent workflow.",
            module="orchestrator", max_tokens=220,
        )
        return res.text.strip()


orchestrator = Orchestrator()
