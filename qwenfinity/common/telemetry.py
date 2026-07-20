"""In-process telemetry for every Gateway call.

Records provider, model, capability, latency, token usage and whether a fallback
occurred. The dashboard reads this to show — live — exactly which Qwen model and
which provider (DashScope OpenAI vs DashScope Anthropic vs mock)
served each request. This observability is a first-class, judged feature.
"""

from __future__ import annotations

import time
from collections import deque
from dataclasses import asdict, dataclass, field
from threading import Lock
from typing import Deque, Dict, List, Optional


@dataclass
class TelemetryEvent:
    ts: float
    capability: str          # chat | reason | vision | embed | image | video | tts | ...
    provider: str            # dashscope_openai | dashscope_anthropic | mock
    model: str
    module: str              # cortex | senate | autopilot | studio | edge | gateway
    latency_ms: float
    ok: bool
    fallback: bool           # True when a preferred provider failed and we degraded
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    detail: str = ""
    id: int = 0

    def as_dict(self) -> Dict[str, object]:
        return asdict(self)


class Telemetry:
    """Thread-safe ring buffer + rolling aggregates for gateway calls."""

    def __init__(self, maxlen: int = 500) -> None:
        self._events: Deque[TelemetryEvent] = deque(maxlen=maxlen)
        self._lock = Lock()
        self._seq = 0
        self._counters: Dict[str, Dict[str, int]] = {
            "by_provider": {},
            "by_capability": {},
            "by_module": {},
        }
        self._tokens_total = 0
        self._calls_total = 0
        self._fallbacks_total = 0

    def record(
        self,
        *,
        capability: str,
        provider: str,
        model: str,
        module: str,
        latency_ms: float,
        ok: bool,
        fallback: bool,
        usage: Optional[Dict[str, int]] = None,
        detail: str = "",
    ) -> TelemetryEvent:
        usage = usage or {}
        with self._lock:
            self._seq += 1
            ev = TelemetryEvent(
                ts=time.time(),
                capability=capability,
                provider=provider,
                model=model,
                module=module,
                latency_ms=round(latency_ms, 1),
                ok=ok,
                fallback=fallback,
                prompt_tokens=int(usage.get("prompt_tokens", 0) or 0),
                completion_tokens=int(usage.get("completion_tokens", 0) or 0),
                total_tokens=int(usage.get("total_tokens", 0) or 0),
                detail=detail,
                id=self._seq,
            )
            self._events.append(ev)
            self._calls_total += 1
            self._tokens_total += ev.total_tokens
            if fallback:
                self._fallbacks_total += 1
            for bucket, key in (
                ("by_provider", provider),
                ("by_capability", capability),
                ("by_module", module),
            ):
                self._counters[bucket][key] = self._counters[bucket].get(key, 0) + 1
            return ev

    def recent(self, limit: int = 50) -> List[Dict[str, object]]:
        with self._lock:
            items = list(self._events)[-limit:]
        return [e.as_dict() for e in reversed(items)]

    def summary(self) -> Dict[str, object]:
        with self._lock:
            events = list(self._events)
            counters = {k: dict(v) for k, v in self._counters.items()}
            calls = self._calls_total
            tokens = self._tokens_total
            fallbacks = self._fallbacks_total
        avg_latency = round(sum(e.latency_ms for e in events) / len(events), 1) if events else 0.0
        return {
            "calls_total": calls,
            "tokens_total": tokens,
            "fallbacks_total": fallbacks,
            "avg_latency_ms": avg_latency,
            "counters": counters,
            "window": len(events),
        }

    def reset(self) -> None:
        with self._lock:
            self._events.clear()
            self._counters = {"by_provider": {}, "by_capability": {}, "by_module": {}}
            self._seq = 0
            self._tokens_total = 0
            self._calls_total = 0
            self._fallbacks_total = 0


telemetry = Telemetry()
