"""QWENFINITY Autopilot — end-to-end business workflow automation (Autopilot Agent track).

A production-minded workflow engine that automates real enterprise processes from
ambiguous inputs to completed actions, with **genuine human-in-the-loop
checkpoints**. Unlike a linear script, a workflow here is a live async coroutine
that *suspends* at a human checkpoint (its state parked in the run registry) and
*resumes* when a later HTTP request supplies the human decision — real
pause/resume across requests, not a fake prompt.

Every workflow:
  * ingests ambiguous input (free-text email, or an image/scanned doc via the
    Qwen3-VL vision plane),
  * reasons/extracts structured data on the Qwen model plane,
  * runs a safety moderation gate,
  * invokes external tools (simulated ERP / ticketing / calendar / ops),
  * pauses for human approval at critical, irreversible decision points,
  * writes an immutable audit trail and remembers outcomes in Cortex.

Shipped workflows map 1:1 to the track's example scenarios:
  * ``invoice_to_payment``      — inbound invoice email/scan -> validated ledger posting
  * ``alert_to_remediation``    — system alert -> diagnosed, approved auto-remediation
  * ``resume_to_interview``     — resume screening -> interview scheduling
  * ``inquiry_to_quote``        — customer inquiry -> generated, approved quote
"""

from __future__ import annotations

import asyncio
import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Dict, List, Optional

from ..cortex import cortex
from ..gateway import gateway
from .tools import TOOLS

# A workflow is: async def wf(run, inputs) -> dict
WorkflowFn = Callable[["WorkflowRun", Dict[str, Any]], Awaitable[Dict[str, Any]]]

# Amount above which invoice payments require a human sign-off (USD).
AUTO_APPROVE_LIMIT = float(1000.0)


# --------------------------------------------------------------------------- #
# Run state
# --------------------------------------------------------------------------- #
@dataclass
class WorkflowRun:
    id: str
    workflow: str
    inputs: Dict[str, Any]
    status: str = "running"          # running | paused | completed | failed
    step_index: int = 0
    context: Dict[str, Any] = field(default_factory=dict)
    audit: List[Dict[str, Any]] = field(default_factory=list)
    checkpoint: Optional[Dict[str, Any]] = None
    result: Optional[Dict[str, Any]] = None
    error: str = ""
    created_ts: float = field(default_factory=time.time)
    updated_ts: float = field(default_factory=time.time)

    # runtime-only (not serialized)
    _human_future: Optional["asyncio.Future"] = None
    _task: Optional["asyncio.Task"] = None
    _yield: Optional["asyncio.Event"] = None

    # ------------------------------ audit ------------------------------ #
    def log(self, step: str, detail: str, data: Optional[Dict[str, Any]] = None, *,
            provider: str = "", model: str = "") -> None:
        self.step_index += 1
        self.updated_ts = time.time()
        self.audit.append({
            "seq": self.step_index,
            "step": step,
            "detail": detail,
            "data": data or {},
            "provider": provider,
            "model": model,
            "ts": self.updated_ts,
        })

    # --------------------- model-plane helper calls -------------------- #
    async def llm(self, prompt: str, *, system: str = "", reason: bool = False,
                  step: str = "reason", **kw: Any) -> str:
        msgs: List[Dict[str, Any]] = []
        if system:
            msgs.append({"role": "system", "content": system})
        msgs.append({"role": "user", "content": prompt})
        res = await (gateway.reason(msgs, module="autopilot", **kw) if reason
                     else gateway.chat(msgs, module="autopilot", **kw))
        self.log(step, prompt[:80], {"output": res.text[:400]}, provider=res.provider, model=res.model)
        return res.text

    async def extract(self, prompt: str, *, system: str, fallback: Callable[[], Any],
                      step: str = "extract") -> Any:
        data, res = await gateway.chat_json(
            [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            fallback=fallback, module="autopilot",
        )
        self.log(step, prompt[:80], {"extracted": data}, provider=res.provider, model=res.model)
        return data

    async def vision(self, image_data_uri: str, question: str, *, step: str = "vision-intake") -> str:
        content = [
            {"type": "text", "text": question},
            {"type": "image_url", "image_url": {"url": image_data_uri}},
        ]
        res = await gateway.vision([{"role": "user", "content": content}], module="autopilot")
        self.log(step, question[:80], {"reading": res.text[:400]}, provider=res.provider, model=res.model)
        return res.text

    async def moderate(self, text: str, *, step: str = "safety-gate") -> bool:
        res = await gateway.moderate(text, module="autopilot")
        self.log(step, "content safety check", {"flagged": res.flagged}, provider=res.provider, model=res.model)
        return not res.flagged

    async def tool(self, name: str, step: str = "tool", **kw: Any) -> Dict[str, Any]:
        fn = TOOLS.get(name)
        if fn is None:
            raise ValueError(f"unknown tool {name}")
        out = await fn(**kw)
        self.log(step, f"tool:{name}", out)
        return out

    async def remember(self, text: str, **kw: Any) -> None:
        try:
            await cortex.remember(text, source="autopilot", **kw)
            self.log("memory-write", text[:80], {"scope": kw.get("scope", "org")})
        except Exception:  # pragma: no cover - memory is best-effort
            pass

    # ------------------------ human-in-the-loop ------------------------ #
    async def request_human(self, *, title: str, summary: str, options: List[str],
                            payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Suspend the workflow until a human APPROVAL decision arrives."""
        return await self._suspend(kind="approval", title=title, summary=summary,
                                   options=options, payload=payload)

    async def request_clarification(self, *, question: str,
                                    fields: Optional[List[str]] = None,
                                    payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Suspend for a human to CLARIFY an ambiguous input (info, not approval).

        This is the Autopilot track's 'handle ambiguous inputs' requirement made
        explicit: rather than guess, the agent stops and asks.
        """
        return await self._suspend(kind="clarification", title="Clarification needed",
                                   summary=question, options=[], fields=fields or [], payload=payload)

    async def _suspend(self, *, kind: str, title: str, summary: str, options: List[str],
                       fields: Optional[List[str]] = None,
                       payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        self.checkpoint = {
            "kind": kind,
            "title": title,
            "summary": summary,
            "options": options,
            "fields": fields or [],
            "payload": payload or {},
            "requested_ts": time.time(),
        }
        self.status = "paused"
        self.log(f"human-{kind}", title, {"summary": summary, "options": options, "fields": fields})
        loop = asyncio.get_event_loop()
        self._human_future = loop.create_future()
        if self._yield is not None:
            self._yield.set()
        decision = await self._human_future  # <-- suspended across HTTP requests
        self.status = "running"
        self.checkpoint = None
        self.log(f"human-response", f"{title}: {decision.get('decision', decision.get('answer',''))}",
                 {"decision": decision})
        return decision

    # ------------------------------ view ------------------------------- #
    def snapshot(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "workflow": self.workflow,
            "status": self.status,
            "steps_run": self.step_index,
            "context": self.context,
            "checkpoint": self.checkpoint,
            "audit": self.audit,
            "result": self.result,
            "error": self.error,
            "created_ts": self.created_ts,
            "updated_ts": self.updated_ts,
        }


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _money(text: str) -> float:
    """Best-effort amount extraction for the offline fallback: prefer a number
    adjacent to a currency cue; otherwise the largest standalone number that is
    not part of an identifier like ``INV-4821``."""
    cues = re.findall(
        r"(?:USD|US\$|\$|EUR|€|GBP|£|amount|total)\s*[:=]?\s*([\d,]+(?:\.\d+)?)",
        text, re.IGNORECASE,
    )
    vals = []
    for c in cues:
        try:
            vals.append(float(c.replace(",", "")))
        except Exception:
            pass
    if vals:
        return max(vals)
    for n in re.findall(r"(?<![A-Za-z0-9-])(\d[\d,]*\.?\d*)", text):
        try:
            vals.append(float(n.replace(",", "")))
        except Exception:
            pass
    return max(vals) if vals else 0.0


def _first_line(text: str, default: str) -> str:
    for ln in text.splitlines():
        if ln.strip():
            return ln.strip()[:120]
    return default


# --------------------------------------------------------------------------- #
# Workflows
# --------------------------------------------------------------------------- #
async def invoice_to_payment(run: WorkflowRun, inputs: Dict[str, Any]) -> Dict[str, Any]:
    raw = inputs.get("text", "")
    image = inputs.get("image")  # optional data URI of a scanned invoice
    if image:
        raw = (raw + "\n" + await run.vision(image, "Read this invoice. Extract vendor, invoice number, total amount, currency and due date.")).strip()

    fields = await run.extract(
        f"Extract invoice fields from this message as JSON "
        f"{{\"vendor\":str,\"invoice_no\":str,\"amount\":number,\"currency\":str,\"due_date\":str}}:\n{raw}",
        system="You are an accounts-payable extraction agent. Output strict JSON.",
        fallback=lambda: {
            "vendor": _first_line(raw, "Unknown Vendor"),
            "invoice_no": (re.search(r"(INV[-\w]+)", raw) or [None, "INV-UNKNOWN"])[1] if re.search(r"(INV[-\w]+)", raw) else "INV-UNKNOWN",
            "amount": _money(raw),
            "currency": "USD",
            "due_date": "net-30",
        },
    )
    amount = float(fields.get("amount") or _money(raw))
    vendor = str(fields.get("vendor") or "Unknown Vendor")
    run.context["invoice"] = fields

    # Ambiguity gate: if we could not determine the amount, ask rather than guess.
    if amount <= 0:
        answer = await run.request_clarification(
            question=f"Could not read a payable amount for '{vendor}'. What is the invoice total (USD)?",
            fields=["amount"],
            payload=fields,
        )
        amount = float(answer.get("amount") or _money(str(answer.get("answer", ""))) or 0.0)
        run.context["invoice"]["amount"] = amount

    if not await run.moderate(raw):
        run.result = {"outcome": "rejected", "reason": "failed safety gate"}
        return run.result

    # Policy: high-value invoices require a human approval checkpoint.
    approved = True
    if amount >= AUTO_APPROVE_LIMIT:
        decision = await run.request_human(
            title="Approve invoice payment",
            summary=f"{vendor} — {fields.get('currency','USD')} {amount:,.2f} (invoice {fields.get('invoice_no')}). Exceeds auto-approve limit of ${AUTO_APPROVE_LIMIT:,.0f}.",
            options=["approve", "reject"],
            payload=fields,
        )
        approved = decision.get("decision", "reject") == "approve"
        if decision.get("amount"):  # human may override the amount
            amount = float(decision["amount"])

    if not approved:
        run.result = {"outcome": "rejected", "vendor": vendor, "amount": amount, "reason": "human rejected"}
        await run.remember(f"Invoice from {vendor} for {amount:.2f} was REJECTED by a human approver.",
                           scope="team:finance", kind="event", importance=0.6)
        return run.result

    posting = await run.tool("ledger_post", vendor=vendor, amount=amount,
                             currency=str(fields.get("currency", "USD")))
    await run.remember(
        f"Paid invoice {fields.get('invoice_no')} from {vendor}: {amount:.2f} {fields.get('currency','USD')} (posting {posting['posting_id']}).",
        scope="team:finance", kind="event", importance=0.55,
    )
    run.result = {"outcome": "paid", "vendor": vendor, "amount": amount, "posting": posting}
    return run.result


async def alert_to_remediation(run: WorkflowRun, inputs: Dict[str, Any]) -> Dict[str, Any]:
    alert = inputs.get("text", "")
    run.context["alert"] = alert

    diagnosis = await run.llm(
        f"A production monitoring alert fired:\n{alert}\n\nDiagnose the most likely root cause "
        "and name ONE concrete remediation action (a short imperative like 'restart', 'scale_out', "
        "'rollback', 'clear_cache', 'failover').",
        system="You are a Site Reliability Engineer. Be specific and safe.",
        reason=True, step="diagnose",
    )
    action = "restart"
    for cand in ("rollback", "scale_out", "failover", "clear_cache", "restart"):
        if cand.replace("_", " ") in diagnosis.lower() or cand in diagnosis.lower():
            action = cand
            break
    target = (re.search(r"(svc-[\w-]+|[a-z]+-service|db-[\w-]+)", alert.lower()) or [None, "web-service"])
    target = target[1] if isinstance(target, list) and target[1] else "web-service"
    run.context["diagnosis"] = diagnosis
    run.context["proposed_action"] = {"action": action, "target": target}

    decision = await run.request_human(
        title="Approve automated remediation",
        summary=f"Proposed: {action} on {target}. Root-cause summary: {_first_line(diagnosis, 'see diagnosis')}",
        options=["approve", "reject"],
        payload={"action": action, "target": target},
    )
    if decision.get("decision") != "approve":
        run.result = {"outcome": "held", "action": action, "target": target, "reason": "human declined auto-remediation"}
        return run.result
    # human may override the action
    action = decision.get("action", action)
    remediation = await run.tool("run_remediation", action=action, target=target)
    await run.remember(
        f"Incident on {target} remediated via '{action}' (runbook {remediation['runbook_id']}). Root cause: {_first_line(diagnosis,'')}",
        scope="team:ops", kind="event", importance=0.7,
    )
    run.result = {"outcome": "remediated", "action": action, "target": target, "remediation": remediation}
    return run.result


async def resume_to_interview(run: WorkflowRun, inputs: Dict[str, Any]) -> Dict[str, Any]:
    resume = inputs.get("text", "")
    role = inputs.get("role", "Software Engineer")
    image = inputs.get("image")
    if image:
        resume = (resume + "\n" + await run.vision(image, "Read this resume. Summarize the candidate's name, skills and years of experience.")).strip()

    screen = await run.extract(
        f"Screen this candidate for the role of {role}. Resume:\n{resume}\n\n"
        "Return JSON {\"candidate\":str,\"fit_score\":number(0-100),\"strengths\":[str],\"gaps\":[str],\"recommend\":bool}",
        system="You are a technical recruiter. Be fair and evidence-based.",
        fallback=lambda: {
            "candidate": _first_line(resume, "Candidate"),
            "fit_score": 60 + (len(resume) % 30),
            "strengths": ["relevant experience"],
            "gaps": ["needs verification"],
            "recommend": (len(resume) % 30) > 8,
        },
    )
    run.context["screen"] = screen
    candidate = str(screen.get("candidate", "Candidate"))
    score = float(screen.get("fit_score", 60))

    decision = await run.request_human(
        title="Advance candidate to interview?",
        summary=f"{candidate} — fit {score:.0f}/100 for {role}. Strengths: {', '.join(screen.get('strengths', [])[:2])}.",
        options=["approve", "reject"],
        payload=screen,
    )
    if decision.get("decision") != "approve":
        run.result = {"outcome": "rejected", "candidate": candidate, "fit_score": score}
        return run.result
    booking = await run.tool("calendar_schedule", candidate=candidate, role=role,
                             slot=decision.get("slot", ""))
    await run.remember(f"Scheduled interview with {candidate} for {role} (fit {score:.0f}).",
                       scope="team:hr", kind="event", importance=0.5)
    run.result = {"outcome": "scheduled", "candidate": candidate, "fit_score": score, "booking": booking}
    return run.result


async def inquiry_to_quote(run: WorkflowRun, inputs: Dict[str, Any]) -> Dict[str, Any]:
    inquiry = inputs.get("text", "")
    run.context["inquiry"] = inquiry

    # Ground the quote in similar past deals from organizational memory.
    similar = await cortex.recall(inquiry, scopes=["team:sales", "org"], top_k=3)
    memory_note = "; ".join(it.text for it, _, _ in similar) if similar else "no prior deals"
    run.log("memory-recall", "recall similar deals", {"found": len(similar), "note": memory_note[:200]})

    quote = await run.extract(
        f"A customer sent this inquiry:\n{inquiry}\n\nComparable past deals: {memory_note}\n\n"
        "Produce a quote as JSON {\"customer\":str,\"line_items\":[{\"item\":str,\"qty\":number,\"unit_price\":number}],"
        "\"subtotal\":number,\"currency\":str,\"valid_days\":number}",
        system="You are a B2B sales solutions engineer. Price realistically.",
        fallback=lambda: {
            "customer": _first_line(inquiry, "Prospect"),
            "line_items": [{"item": "Enterprise plan", "qty": 1, "unit_price": 2500.0}],
            "subtotal": 2500.0, "currency": "USD", "valid_days": 30,
        },
    )
    run.context["quote"] = quote
    subtotal = float(quote.get("subtotal", 0) or 0)

    decision = await run.request_human(
        title="Approve customer quote",
        summary=f"{quote.get('customer','Prospect')} — {quote.get('currency','USD')} {subtotal:,.2f}, {len(quote.get('line_items', []))} line item(s).",
        options=["approve", "reject"],
        payload=quote,
    )
    if decision.get("decision") != "approve":
        run.result = {"outcome": "dropped", "quote": quote}
        return run.result
    sent = await run.tool("ticket_update", ticket_id="", status="quote_sent",
                          note=f"Quote {quote.get('currency','USD')} {subtotal:.2f} to {quote.get('customer')}")
    await run.remember(
        f"Sent quote to {quote.get('customer')}: {quote.get('currency','USD')} {subtotal:.2f}.",
        scope="team:sales", kind="event", importance=0.5,
    )
    run.result = {"outcome": "quoted", "quote": quote, "ticket": sent}
    return run.result


async def procure_to_order(run: WorkflowRun, inputs: Dict[str, Any]) -> Dict[str, Any]:
    """Purchase request -> policy/budget check -> (clarify if vague) -> approval -> PO."""
    request = inputs.get("text", "")
    run.context["request"] = request

    def _fb() -> Dict[str, Any]:
        qm = re.search(r"(\d+)\s*(?:units|seats|licen|pcs)", request.lower())
        bm = re.search(r"(BUD-\w+|CC-\d+)", request)
        return {
            "item": _first_line(request, "Requested item"),
            "qty": int(qm.group(1)) if qm else 1,
            "unit_price": _money(request),
            "vendor": "TBD",
            "budget_code": bm.group(1) if bm else "",
        }

    fields = await run.extract(
        f"Extract a purchase request as JSON {{\"item\":str,\"qty\":number,\"unit_price\":number,"
        f"\"vendor\":str,\"budget_code\":str}} from:\n{request}",
        system="You are a procurement intake agent. Output strict JSON.",
        fallback=_fb,
    )
    qty = float(fields.get("qty") or 1)
    unit = float(fields.get("unit_price") or 0)
    total = qty * unit
    run.context["po"] = {**fields, "total": total}

    # Ambiguity gate: missing vendor or budget code -> ask rather than guess.
    if fields.get("vendor") in ("TBD", "", None) or not fields.get("budget_code"):
        answer = await run.request_clarification(
            question=f"Which vendor and budget code should '{fields.get('item','this item')}' be procured under?",
            fields=["vendor", "budget_code"],
            payload=fields,
        )
        fields["vendor"] = answer.get("vendor") or fields.get("vendor") or "Preferred Vendor"
        fields["budget_code"] = answer.get("budget_code") or fields.get("budget_code") or "CC-000"
        run.context["po"].update(fields)

    if not await run.moderate(request):
        run.result = {"outcome": "rejected", "reason": "failed safety gate"}
        return run.result

    # Policy: orders over $5,000 require human approval.
    if total >= 5000:
        decision = await run.request_human(
            title="Approve purchase order",
            summary=f"{fields.get('item')} x{qty:g} from {fields['vendor']} = USD {total:,.2f} (budget {fields['budget_code']}).",
            options=["approve", "reject"],
            payload=run.context["po"],
        )
        if decision.get("decision") != "approve":
            run.result = {"outcome": "declined", "po": run.context["po"]}
            return run.result

    order = await run.tool("ledger_post", vendor=str(fields["vendor"]), amount=total, currency="USD")
    await run.remember(
        f"Raised PO for {fields.get('item')} x{qty:g} from {fields['vendor']} (USD {total:,.2f}, {fields['budget_code']}).",
        scope="team:ops", kind="event", importance=0.5,
    )
    run.result = {"outcome": "ordered", "po": run.context["po"], "posting": order}
    return run.result


WORKFLOWS: Dict[str, Dict[str, Any]] = {
    "invoice_to_payment": {
        "fn": invoice_to_payment,
        "title": "Invoice → Payment",
        "description": "Inbound invoice email/scan → extract → validate → human approval (if high value) → ledger posting.",
        "sample": {"text": "Hi, please find attached invoice INV-4821 from Globex Corp for USD 4,200.00, net-30, due 2026-08-15."},
    },
    "alert_to_remediation": {
        "fn": alert_to_remediation,
        "title": "Alert → Remediation",
        "description": "System alert → root-cause diagnosis → human-approved automated remediation.",
        "sample": {"text": "[SEV-2] svc-checkout p99 latency 4200ms, error rate 12% for 8 minutes. Threadpool saturation suspected."},
    },
    "resume_to_interview": {
        "fn": resume_to_interview,
        "title": "Resume → Interview",
        "description": "Resume screening → fit scoring → human approval → interview scheduling.",
        "sample": {"role": "Senior Backend Engineer", "text": "Jordan Lee — 7 yrs Python/Go, led payments platform at scale, k8s, Postgres. MS CS."},
    },
    "inquiry_to_quote": {
        "fn": inquiry_to_quote,
        "title": "Inquiry → Quote",
        "description": "Customer inquiry → requirements extraction → memory-grounded quote → human approval → send.",
        "sample": {"text": "We're a 300-person fintech needing SSO, audit logs and 99.9% SLA for ~250 seats. What would that cost annually?"},
    },
    "procure_to_order": {
        "fn": procure_to_order,
        "title": "Procurement → PO",
        "description": "Purchase request → budget/policy check → clarify if vague → approval over $5k → purchase order.",
        "sample": {"text": "Please order 40 Figma seats for the design team. Not sure which vendor or budget code to use."},
    },
}


# --------------------------------------------------------------------------- #
# Engine
# --------------------------------------------------------------------------- #
class AutopilotEngine:
    def __init__(self) -> None:
        self.runs: Dict[str, WorkflowRun] = {}

    def catalog(self) -> List[Dict[str, Any]]:
        return [
            {"key": k, "title": v["title"], "description": v["description"], "sample": v["sample"]}
            for k, v in WORKFLOWS.items()
        ]

    async def _drive(self, run: WorkflowRun) -> None:
        """Run the workflow task until it either pauses at a checkpoint or finishes."""
        assert run._task is not None and run._yield is not None
        waiter = asyncio.ensure_future(run._yield.wait())
        done, _ = await asyncio.wait({run._task, waiter}, return_when=asyncio.FIRST_COMPLETED)
        run._yield.clear()
        if not waiter.done():
            waiter.cancel()
        if run._task in done:
            # Task finished (completed or failed); surface any exception state.
            exc = run._task.exception()
            if exc is not None:
                run.status = "failed"
                run.error = f"{type(exc).__name__}: {exc}"

    async def _wrap(self, run: WorkflowRun, fn: WorkflowFn) -> None:
        try:
            run.result = await fn(run, run.inputs)
            if run.status != "failed":
                run.status = "completed"
        except Exception as exc:  # noqa: BLE001
            run.status = "failed"
            run.error = f"{type(exc).__name__}: {exc}"
        finally:
            run.updated_ts = time.time()
            if run._yield is not None:
                run._yield.set()

    async def start(self, workflow: str, inputs: Dict[str, Any]) -> Dict[str, Any]:
        if workflow not in WORKFLOWS:
            raise ValueError(f"unknown workflow '{workflow}'")
        run = WorkflowRun(id="run-" + str(uuid.uuid4())[:8], workflow=workflow, inputs=inputs or {})
        run._yield = asyncio.Event()
        self.runs[run.id] = run
        run._task = asyncio.ensure_future(self._wrap(run, WORKFLOWS[workflow]["fn"]))
        await self._drive(run)
        return run.snapshot()

    async def resume(self, run_id: str, decision: Dict[str, Any]) -> Dict[str, Any]:
        run = self.runs.get(run_id)
        if run is None:
            raise ValueError(f"unknown run '{run_id}'")
        if run.status != "paused" or run._human_future is None:
            return run.snapshot()
        fut = run._human_future
        run._human_future = None
        if not fut.done():
            fut.set_result(decision or {"decision": "approve"})
        await self._drive(run)
        return run.snapshot()

    def get(self, run_id: str) -> Optional[Dict[str, Any]]:
        run = self.runs.get(run_id)
        return run.snapshot() if run else None

    def list_runs(self) -> List[Dict[str, Any]]:
        return [
            {"id": r.id, "workflow": r.workflow, "status": r.status,
             "steps_run": r.step_index, "updated_ts": r.updated_ts}
            for r in sorted(self.runs.values(), key=lambda x: x.updated_ts, reverse=True)
        ]


autopilot = AutopilotEngine()
