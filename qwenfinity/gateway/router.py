"""The QWENFINITY Gateway — one Qwen Cloud model plane, many providers.

Routes each capability call through the configured provider preference
(DashScope OpenAI -> DashScope Anthropic -> mock), timing every attempt,
recording telemetry, and failing over gracefully so a missing key or a
network blip never crashes the suite. ``chat_json`` adds structured-output parsing
with a deterministic module-supplied fallback.
"""

from __future__ import annotations

import json
import math
import re
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from ..common.telemetry import telemetry
from ..config import settings
from .dashscope_anthropic import DashScopeAnthropicProvider
from .dashscope_openai import DashScopeOpenAIProvider
from .mock import MockProvider
from .types import (
    AudioResult,
    ChatResult,
    EmbedResult,
    ImageResult,
    ModerationResult,
    VideoResult,
)

_JSON_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)
_THINK = re.compile(r"<think>.*?</think>\s*", re.DOTALL | re.IGNORECASE)
_THINK_OPEN = re.compile(r"^\s*<think>.*$", re.DOTALL | re.IGNORECASE)


def _strip_think(text: str) -> str:
    """Remove <think>…</think> reasoning blocks from a model's visible answer."""
    if "<think>" not in text.lower():
        return text
    out = _THINK.sub("", text)
    # Handle an unterminated <think> (truncated output): drop from the tag on.
    if "<think>" in out.lower():
        out = _THINK_OPEN.sub("", out)
    return out.strip() or text.strip()


class Gateway:
    def __init__(self) -> None:
        self.providers = {
            "dashscope_openai": DashScopeOpenAIProvider(),
            "dashscope_anthropic": DashScopeAnthropicProvider(),
            "mock": MockProvider(),
        }

    # ------------------------------------------------------------------ #
    def _chain(self, capability: str) -> List[str]:
        order = list(settings.provider_order.get(capability, ["mock"]))
        if "mock" not in order:
            order.append("mock")
        # Keep only providers that exist and are available; mock always stays.
        chain = [p for p in order if p == "mock" or (p in self.providers and self.providers[p].available())]
        if "mock" not in chain:
            chain.append("mock")
        return chain

    async def _run(self, capability: str, method: str, *args: Any, module: str = "gateway", **kw: Any):
        chain = self._chain(capability)
        preferred = chain[0] if chain else "mock"
        last_exc: Optional[Exception] = None
        for idx, pname in enumerate(chain):
            provider = self.providers[pname]
            fn = getattr(provider, method, None)
            if fn is None:
                continue
            t0 = time.perf_counter()
            try:
                result = await fn(*args, **kw)
                latency = (time.perf_counter() - t0) * 1000.0
                fallback = (pname != preferred) or (pname == "mock" and preferred != "mock")
                result.latency_ms = round(latency, 1)
                result.fallback = fallback
                # Reasoning Qwen models (e.g. Qwen3-32B) emit <think>…</think>;
                # keep the final answer clean for display (JSON parsing already
                # handles the raw text via balanced extraction).
                if getattr(result, "text", None):
                    result.text = _strip_think(result.text)
                telemetry.record(
                    capability=capability,
                    provider=pname,
                    model=getattr(result, "model", "") or provider.model_for(capability),
                    module=module,
                    latency_ms=latency,
                    ok=True,
                    fallback=fallback,
                    usage=getattr(result, "usage", {}) or {},
                    detail=method,
                )
                return result
            except Exception as exc:  # noqa: BLE001 - deliberate degrade-and-continue
                latency = (time.perf_counter() - t0) * 1000.0
                last_exc = exc
                telemetry.record(
                    capability=capability,
                    provider=pname,
                    model=provider.model_for(capability),
                    module=module,
                    latency_ms=latency,
                    ok=False,
                    fallback=True,
                    detail=f"{method} error: {type(exc).__name__}: {str(exc)[:120]}",
                )
                continue
        raise RuntimeError(f"All providers failed for {capability}: {last_exc}")

    # ----------------------------- public API -------------------------- #
    async def chat(self, messages: List[Dict[str, Any]], *, module: str = "gateway", **kw: Any) -> ChatResult:
        return await self._run("chat", "chat", messages, module=module, **kw)

    async def reason(self, messages: List[Dict[str, Any]], *, module: str = "gateway", **kw: Any) -> ChatResult:
        return await self._run("reason", "reason", messages, module=module, **kw)

    async def vision(self, messages: List[Dict[str, Any]], *, module: str = "gateway", **kw: Any) -> ChatResult:
        return await self._run("vision", "vision", messages, module=module, **kw)

    async def embed(self, texts: List[str], *, module: str = "gateway", **kw: Any) -> EmbedResult:
        dim = int(kw.pop("dim", settings.embed_dim))
        kw["dim"] = dim
        res = await self._run("embed", "embed", texts, module=module, **kw)
        # Canonicalize every vector to ``dim`` so the memory store never mixes
        # dimensions across providers (mock 512 vs DashScope 512).
        if res.vectors and (res.dim != dim or len(res.vectors[0]) != dim):
            res.vectors = [_fit_norm(v, dim) for v in res.vectors]
            res.dim = dim
        return res

    async def image(self, prompt: str, *, module: str = "gateway", **kw: Any) -> ImageResult:
        return await self._run("image", "image", prompt, module=module, **kw)

    async def video(self, prompt: str, *, module: str = "gateway", **kw: Any) -> VideoResult:
        return await self._run("video", "video", prompt, module=module, **kw)

    async def tts(self, text: str, *, module: str = "gateway", **kw: Any) -> AudioResult:
        return await self._run("tts", "tts", text, module=module, **kw)

    async def moderate(self, text: str, *, module: str = "gateway", **kw: Any) -> ModerationResult:
        return await self._run("moderate", "moderate", text, module=module, **kw)

    # --------------------------- convenience --------------------------- #
    async def chat_text(self, prompt: str, *, system: str = "", module: str = "gateway", **kw: Any) -> ChatResult:
        messages: List[Dict[str, Any]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        return await self.chat(messages, module=module, **kw)

    async def chat_json(
        self,
        messages: List[Dict[str, Any]],
        *,
        fallback: Callable[[], Any],
        module: str = "gateway",
        use_reasoning: bool = False,
        **kw: Any,
    ) -> Tuple[Any, ChatResult]:
        """Ask for JSON; parse robustly; fall back to a deterministic synthesizer.

        ``fallback`` is a zero-arg callable returning valid structured data. This
        guarantees every module produces well-formed output even when the model is
        unavailable or returns unparseable text (e.g. the offline mock).
        """
        msgs = list(messages)
        msgs.append(
            {
                "role": "system",
                "content": "Respond with ONLY valid minified JSON. No prose, no markdown fences.",
            }
        )
        result = await (self.reason(msgs, module=module, **kw) if use_reasoning else self.chat(msgs, module=module, **kw))
        data = _extract_json(result.text)
        if data is None:
            data = fallback()
            result.fallback = True
        return data, result

    def health(self) -> Dict[str, Any]:
        return {
            "providers": {
                name: {"available": p.available(), "models": settings.models.get(name, {})}
                for name, p in self.providers.items()
            },
            "provider_order": settings.provider_order,
            "config": settings.masked(),
        }


def _fit_norm(vec: List[float], dim: int) -> List[float]:
    """Truncate or zero-pad a vector to ``dim`` and L2-normalize it.

    Guarantees the memory store only ever indexes vectors of one dimension,
    regardless of which provider (or offline engine) produced them.
    """
    v = list(vec[:dim])
    if len(v) < dim:
        v = v + [0.0] * (dim - len(v))
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def _extract_json(text: str) -> Optional[Any]:
    if not text:
        return None
    # Reasoning models (e.g. Qwen3-32B) emit <think>…</think> traces whose braces
    # would otherwise capture the wrong substring — strip them first.
    text = re.sub(r"<think>.*?</think>", " ", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<think>.*", " ", text, flags=re.DOTALL | re.IGNORECASE)

    m = _JSON_FENCE.search(text)
    if m:
        try:
            return json.loads(m.group(1).strip())
        except Exception:
            pass
    stripped = text.strip()
    try:
        return json.loads(stripped)
    except Exception:
        pass
    # Try every balanced object/array candidate; return the first that parses.
    for cand in _balanced_candidates(stripped):
        try:
            return json.loads(cand)
        except Exception:
            continue
    return None


def _balanced_candidates(text: str):
    """Yield balanced {...} / [...] substrings starting at each opener, longest
    (outermost) first at each position, so nested braces never truncate a match."""
    pairs = {"{": "}", "[": "]"}
    for i, ch in enumerate(text):
        if ch not in pairs:
            continue
        close = pairs[ch]
        depth = 0
        for j in range(i, len(text)):
            if text[j] == ch:
                depth += 1
            elif text[j] == close:
                depth -= 1
                if depth == 0:
                    yield text[i : j + 1]
                    break


# Singleton used across the app.
gateway = Gateway()
