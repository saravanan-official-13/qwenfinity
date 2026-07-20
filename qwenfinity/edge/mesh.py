"""QWENFINITY Edge — edge-cloud device mesh (EdgeAgent track).

A mesh of Qwen-powered physical/IoT agents that **perceive** via edge sensors,
**reason** via the cloud model plane (Qwen3-VL for camera frames, Qwen3 for
sensor text), and **act locally**. The module demonstrates the three things the
track asks for:

  1. **Robust edge-cloud orchestration under bandwidth/latency constraints** —
     each device chooses its inference path from its live link quality:
       * ``online``   -> full cloud VLM/LLM call
       * ``degraded`` -> cloud call with a compressed payload + tight timeout,
                         falling back to the local model if it overruns
       * ``offline``  -> pure on-device inference, no network at all
  2. **Privacy-aware data handling** — every observation is redacted on-device
     (``edge.privacy``) before any cloud transmission.
  3. **Graceful degradation** — the local model is a fast rule-based classifier
     that always yields a safe action, so the device keeps working with no cloud.
"""

from __future__ import annotations

import asyncio
import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from ..cortex import cortex
from ..gateway import gateway
from .privacy import redact_observation

LINK_QUALITY = ("online", "degraded", "offline")

# Per-device-type local rule set: keyword -> (assessment, local action).
_LOCAL_RULES: Dict[str, List[Any]] = {
    "safety-camera": [
        ("no helmet|no ppe|missing helmet|bare head", "PPE violation", "raise_safety_alarm"),
        ("smoke|fire|flame", "fire hazard", "trigger_suppression"),
        ("spill|wet floor|leak", "slip hazard", "dispatch_cleanup"),
        ("blocked exit|obstruct", "blocked egress", "notify_facilities"),
    ],
    "shelf-sensor": [
        ("empty|out of stock|stockout|0 units|depleted", "stock-out", "reorder_sku"),
        ("low|few left|below par", "low stock", "flag_replenishment"),
        ("misplaced|wrong shelf", "planogram drift", "notify_merchandiser"),
    ],
    "inspection-drone": [
        ("crack|fracture|corrosion|rust", "structural defect", "open_workorder"),
        ("leak|drip|seep", "fluid leak", "isolate_valve"),
        ("overheat|hot spot|thermal", "thermal anomaly", "reduce_load"),
    ],
    "building-sensor": [
        ("co2|air quality|stuffy", "air-quality drop", "boost_ventilation"),
        ("occupancy high|crowded|over capacity", "overcrowding", "rebalance_hvac"),
        ("empty|no occupancy|vacant", "vacancy", "enter_eco_mode"),
    ],
}
_DEFAULT_ACTION = ("nominal", "log_only")

# Findings serious enough to auto-open a remediation case in Autopilot.
CRITICAL_ASSESSMENTS = {
    "fire hazard", "structural defect", "PPE violation", "fluid leak",
    "thermal anomaly", "blocked egress",
}


@dataclass
class EdgeDevice:
    id: str
    name: str
    kind: str                       # safety-camera | shelf-sensor | inspection-drone | building-sensor
    site: str = "site-A"
    link: str = "online"            # online | degraded | offline
    modality: str = "text"          # text | vision
    events: int = 0

    def describe(self) -> Dict[str, Any]:
        return {"id": self.id, "name": self.name, "kind": self.kind, "site": self.site,
                "link": self.link, "modality": self.modality, "events": self.events}


def _local_infer(kind: str, text: str) -> Dict[str, Any]:
    low = (text or "").lower()
    for pattern, assessment, action in _LOCAL_RULES.get(kind, []):
        if re.search(pattern, low):
            return {"assessment": assessment, "action": action, "engine": "edge-local-rules", "confidence": 0.72}
    return {"assessment": _DEFAULT_ACTION[0], "action": _DEFAULT_ACTION[1], "engine": "edge-local-rules", "confidence": 0.4}


class EdgeMesh:
    def __init__(self) -> None:
        self.devices: Dict[str, EdgeDevice] = {}
        self._offline_queue: List[Dict[str, Any]] = []
        self._seed_default()

    def _seed_default(self) -> None:
        for d in [
            EdgeDevice(id="cam-01", name="Line-3 Safety Cam", kind="safety-camera", site="Plant-Shenzhen", modality="vision"),
            EdgeDevice(id="shelf-07", name="Aisle-7 Shelf Sensor", kind="shelf-sensor", site="Store-114", modality="text"),
            EdgeDevice(id="drone-02", name="Pipeline Inspection Drone", kind="inspection-drone", site="Refinery-North", modality="vision"),
            EdgeDevice(id="bldg-05", name="Floor-5 Environment Node", kind="building-sensor", site="HQ-Tower", modality="text"),
        ]:
            self.devices[d.id] = d

    # --------------------------- registration -------------------------- #
    def register(self, name: str, kind: str, *, site: str = "site-A", modality: str = "text") -> EdgeDevice:
        dev = EdgeDevice(id=(kind[:3] + "-" + str(uuid.uuid4())[:4]), name=name, kind=kind, site=site, modality=modality)
        self.devices[dev.id] = dev
        return dev

    def set_link(self, device_id: str, link: str) -> None:
        if device_id in self.devices and link in LINK_QUALITY:
            self.devices[device_id].link = link

    def list_devices(self) -> List[Dict[str, Any]]:
        return [d.describe() for d in self.devices.values()]

    # ---------------------------- perception --------------------------- #
    async def perceive(
        self,
        device_id: str,
        observation: Dict[str, Any],
        *,
        link: Optional[str] = None,
    ) -> Dict[str, Any]:
        dev = self.devices.get(device_id)
        if dev is None:
            raise ValueError(f"unknown device '{device_id}'")
        if link:
            self.set_link(device_id, link)
        t0 = time.perf_counter()

        # 1) Privacy redaction on-device BEFORE anything leaves the edge.
        safe = redact_observation(observation)
        privacy = safe.get("_privacy", {})
        obs_text = safe.get("text", "")
        image = observation.get("image")  # raw frame stays local unless online+no-people

        path = dev.link
        decision: Dict[str, Any] = {}
        used_cloud = False
        degraded = False

        if dev.link == "offline":
            # 2a) Pure on-device inference — no network at all.
            decision = _local_infer(dev.kind, obs_text)
            path = "offline/local"
        else:
            # 2b) Cloud reasoning via the Qwen plane (with local safety net).
            try:
                budget = 512 if dev.link == "online" else 200
                if dev.modality == "vision" and image and not privacy.get("image_pii"):
                    content = [
                        {"type": "text", "text": _vision_prompt(dev.kind)},
                        {"type": "image_url", "image_url": {"url": image}},
                    ]
                    res = await asyncio.wait_for(
                        gateway.vision([{"role": "user", "content": content}], module="edge"),
                        timeout=(gateway_timeout(dev.link)),
                    )
                else:
                    prompt = (
                        f"Edge device '{dev.name}' ({dev.kind}) reports: {obs_text or '[frame withheld for privacy]'}\n"
                        f"{_vision_prompt(dev.kind)} Reply as JSON "
                        "{\"assessment\":str,\"action\":str,\"confidence\":number}."
                    )
                    data, cres = await gateway.chat_json(
                        [{"role": "system", "content": "You are an edge perception agent. Be terse and safe."},
                         {"role": "user", "content": prompt}],
                        fallback=lambda: _local_infer(dev.kind, obs_text),
                        module="edge",
                        max_tokens=budget,
                    )
                    res = cres
                    if isinstance(data, dict) and data.get("action"):
                        decision = {**data, "engine": f"cloud:{cres.model}"}
                if not decision:
                    # vision path returns free text -> map to a local action safely
                    local = _local_infer(dev.kind, getattr(res, "text", "") or obs_text)
                    decision = {"assessment": (getattr(res, "text", "") or local["assessment"])[:120],
                                "action": local["action"], "confidence": 0.66,
                                "engine": f"cloud:{getattr(res,'model','')}"}
                used_cloud = True
                degraded = dev.link == "degraded"
                path = "online/cloud" if dev.link == "online" else "degraded/cloud"
            except Exception:
                # 3) Graceful degradation: fall back to on-device rules.
                decision = _local_infer(dev.kind, obs_text)
                path = f"{dev.link}->local-fallback"
                degraded = True

        dev.events += 1
        latency = round((time.perf_counter() - t0) * 1000.0, 1)

        assessment = decision.get("assessment")
        escalation = None
        queued = False
        if assessment not in ("nominal", None, ""):
            note = f"[{dev.site}] {dev.name} detected '{assessment}' -> {decision.get('action')}."
            if dev.link == "offline":
                # Offline-first: no network, so park the finding on-device until sync.
                self._offline_queue.append({
                    "device": dev.name, "site": dev.site, "assessment": assessment,
                    "action": decision.get("action"), "note": note, "ts": time.time(),
                })
                queued = True
            else:
                try:
                    await cortex.remember(
                        note, scope="team:ops", kind="event",
                        importance=0.65 if decision.get("action") not in ("log_only",) else 0.3,
                        source="edge",
                    )
                except Exception:
                    pass
                # Auto-escalate critical findings into an Autopilot remediation case.
                if assessment in CRITICAL_ASSESSMENTS:
                    escalation = await self._escalate(dev, decision)

        return {
            "device": dev.describe(),
            "link": dev.link,
            "path": path,
            "used_cloud": used_cloud,
            "degraded": degraded,
            "privacy": privacy,
            "observation_sanitized": obs_text,
            "decision": decision,
            "action_executed": decision.get("action"),
            "queued_offline": queued,
            "escalation": escalation,
            "latency_ms": latency,
        }

    async def _escalate(self, dev: "EdgeDevice", decision: Dict[str, Any]) -> Dict[str, Any]:
        """A critical edge finding auto-opens an Autopilot remediation case."""
        from ..autopilot import autopilot

        alert = (f"[EDGE-ESCALATION] {dev.name} at {dev.site}: {decision.get('assessment')} detected. "
                 f"Recommended action: {decision.get('action')}.")
        try:
            snap = await autopilot.start("alert_to_remediation", {"text": alert})
            return {"run_id": snap["id"], "status": snap["status"],
                    "workflow": "alert_to_remediation", "assessment": decision.get("assessment")}
        except Exception as exc:  # pragma: no cover
            return {"error": f"{type(exc).__name__}: {exc}"}

    async def sync(self) -> Dict[str, Any]:
        """Flush queued offline findings into Cortex once connectivity returns."""
        flushed = list(self._offline_queue)
        self._offline_queue.clear()
        synced = 0
        for f in flushed:
            try:
                await cortex.remember(f["note"], scope="team:ops", kind="event",
                                      importance=0.55, source="edge-sync")
                synced += 1
            except Exception:
                pass
        return {"synced": synced, "flushed": flushed, "queue_remaining": len(self._offline_queue)}

    def queue_status(self) -> Dict[str, Any]:
        return {"pending": len(self._offline_queue), "items": list(self._offline_queue)}

    async def sweep(self, observations: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Run a batch of observations across the mesh (mixed link qualities)."""
        results = await asyncio.gather(*[
            self.perceive(o["device_id"], o.get("observation", {}), link=o.get("link"))
            for o in observations
        ])
        by_path: Dict[str, int] = {}
        cloud = 0
        escalations = 0
        queued = 0
        for r in results:
            by_path[r["path"]] = by_path.get(r["path"], 0) + 1
            cloud += 1 if r["used_cloud"] else 0
            escalations += 1 if r.get("escalation") else 0
            queued += 1 if r.get("queued_offline") else 0
        return {
            "count": len(results),
            "cloud_calls": cloud,
            "local_calls": len(results) - cloud,
            "escalations": escalations,
            "queued_offline": queued,
            "by_path": by_path,
            "results": results,
        }

    def scenarios(self) -> List[Dict[str, Any]]:
        return [
            {"device_id": "cam-01", "link": "online",
             "observation": {"text": "Worker at press with no helmet near moving parts. Mr. John Doe, badge EMP-4471.", "contains_people": True}},
            {"device_id": "shelf-07", "link": "degraded",
             "observation": {"text": "SKU 88213 shelf empty, 0 units, customer asked for restock, call 555-233-9910."}},
            {"device_id": "drone-02", "link": "offline",
             "observation": {"text": "Visible corrosion and a hairline crack on weld seam of pipeline segment 12."}},
            {"device_id": "bldg-05", "link": "online",
             "observation": {"text": "CO2 1180ppm on floor 5, occupancy high, air feels stuffy."}},
        ]


def _vision_prompt(kind: str) -> str:
    return {
        "safety-camera": "Assess worker safety / PPE compliance and hazards; choose one action.",
        "shelf-sensor": "Assess shelf stock status; choose one replenishment action.",
        "inspection-drone": "Assess equipment condition for defects; choose one maintenance action.",
        "building-sensor": "Assess environmental/occupancy status; choose one building action.",
    }.get(kind, "Assess the situation and choose one safe action.")


def gateway_timeout(link: str) -> float:
    # Tight timeout on degraded links so we fall back to local quickly.
    return 30.0 if link == "online" else 6.0


mesh = EdgeMesh()
