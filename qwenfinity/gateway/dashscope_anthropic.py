"""DashScope provider via the Anthropic-compatible endpoint.

Base URL: https://dashscope-intl.aliyuncs.com/apps/anthropic
Uses the official Anthropic SDK (AsyncAnthropic) pointed at Alibaba Cloud DashScope,
so QWENFINITY speaks BOTH the OpenAI and the Anthropic wire protocols to Qwen models.
Implements chat / reason / vision by translating OpenAI-style messages into the
Anthropic Messages format (system hoisted out, content blocks for images).
"""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

from ..config import settings
from .types import BaseProvider, ChatResult, ProviderUnavailable

try:
    from anthropic import AsyncAnthropic

    _HAVE_ANTHROPIC = True
except Exception:  # pragma: no cover
    _HAVE_ANTHROPIC = False


def _split(messages: List[Dict[str, Any]]) -> Tuple[str, List[Dict[str, Any]]]:
    """Hoist system messages; translate the rest into Anthropic message blocks."""
    system_parts: List[str] = []
    conv: List[Dict[str, Any]] = []
    for m in messages:
        role = m.get("role")
        content = m.get("content", "")
        if role == "system":
            system_parts.append(content if isinstance(content, str) else str(content))
            continue
        if isinstance(content, list):  # multimodal (OpenAI shape) -> Anthropic blocks
            blocks: List[Dict[str, Any]] = []
            for part in content:
                if not isinstance(part, dict):
                    blocks.append({"type": "text", "text": str(part)})
                elif part.get("type") == "text":
                    blocks.append({"type": "text", "text": part.get("text", "")})
                elif part.get("type") == "image_url":
                    url = part.get("image_url", {}).get("url", "")
                    if url.startswith("data:") and ";base64," in url:
                        header, b64 = url.split(";base64,", 1)
                        media_type = header.split(":", 1)[1] if ":" in header else "image/png"
                        blocks.append(
                            {
                                "type": "image",
                                "source": {"type": "base64", "media_type": media_type, "data": b64},
                            }
                        )
                    else:
                        blocks.append({"type": "image", "source": {"type": "url", "url": url}})
            conv.append({"role": "user" if role == "user" else "assistant", "content": blocks})
        else:
            conv.append({"role": "user" if role == "user" else "assistant", "content": str(content)})
    if not conv:
        conv = [{"role": "user", "content": ""}]
    return "\n".join(system_parts), conv


class DashScopeAnthropicProvider(BaseProvider):
    name = "dashscope_anthropic"

    def __init__(self) -> None:
        self._client = None

    def available(self) -> bool:
        return _HAVE_ANTHROPIC and settings.dashscope_enabled

    def _get_client(self):
        if not self.available():
            raise ProviderUnavailable("DashScope Anthropic provider not configured")
        if self._client is None:
            self._client = AsyncAnthropic(
                api_key=settings.dashscope_api_key,
                base_url=settings.dashscope_anthropic_base_url,
                timeout=settings.request_timeout,
                max_retries=1,
            )
        return self._client

    @staticmethod
    def _usage(resp: Any) -> Dict[str, int]:
        u = getattr(resp, "usage", None)
        if not u:
            return {}
        pt = getattr(u, "input_tokens", 0) or 0
        ct = getattr(u, "output_tokens", 0) or 0
        return {"prompt_tokens": pt, "completion_tokens": ct, "total_tokens": pt + ct}

    @staticmethod
    def _text(resp: Any) -> str:
        parts = []
        for block in getattr(resp, "content", []) or []:
            if getattr(block, "type", None) == "text":
                parts.append(getattr(block, "text", ""))
        return "".join(parts)

    async def chat(self, messages: List[Dict[str, Any]], **kw: Any) -> ChatResult:
        client = self._get_client()
        model = kw.get("model") or self.model_for("chat")
        system, conv = _split(messages)
        params: Dict[str, Any] = {
            "model": model,
            "max_tokens": kw.get("max_tokens", 1024),
            "messages": conv,
        }
        if system:
            params["system"] = system
        if kw.get("temperature") is not None:
            params["temperature"] = kw.get("temperature")
        resp = await client.messages.create(**params)
        return ChatResult(
            text=self._text(resp),
            provider=self.name,
            model=model,
            usage=self._usage(resp),
        )

    async def reason(self, messages: List[Dict[str, Any]], **kw: Any) -> ChatResult:
        # Nudge step-by-step reasoning via a system suffix (portable across models).
        msgs = list(messages)
        msgs.insert(0, {"role": "system", "content": "Think step by step, then give a decisive answer."})
        return await self.chat(msgs, model=kw.get("model") or self.model_for("reason"), **{k: v for k, v in kw.items() if k != "model"})

    async def vision(self, messages: List[Dict[str, Any]], **kw: Any) -> ChatResult:
        return await self.chat(messages, model=kw.get("model") or self.model_for("vision"), **{k: v for k, v in kw.items() if k != "model"})
