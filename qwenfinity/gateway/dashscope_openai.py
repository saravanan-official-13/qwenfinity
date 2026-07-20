"""DashScope provider via the OpenAI-compatible endpoint.

Base URL: https://dashscope-intl.aliyuncs.com/compatible-mode/v1
Uses the official OpenAI SDK (AsyncOpenAI) pointed at Alibaba Cloud DashScope.
Implements chat / reason / vision / embed / moderate. Media generation (image,
video, tts) is delegated to the native DashScope REST helper in ``alibaba_cloud``.
"""

from __future__ import annotations

from typing import Any, Dict, List

from ..config import settings
from .types import (
    BaseProvider,
    ChatResult,
    CapabilityUnsupported,
    EmbedResult,
    ModerationResult,
    ProviderUnavailable,
)

try:
    from openai import AsyncOpenAI

    _HAVE_OPENAI = True
except Exception:  # pragma: no cover
    _HAVE_OPENAI = False


class DashScopeOpenAIProvider(BaseProvider):
    name = "dashscope_openai"

    def __init__(self) -> None:
        self._client = None

    def available(self) -> bool:
        return _HAVE_OPENAI and settings.dashscope_enabled

    def _get_client(self):
        if not self.available():
            raise ProviderUnavailable("DashScope OpenAI provider not configured")
        if self._client is None:
            self._client = AsyncOpenAI(
                api_key=settings.dashscope_api_key,
                base_url=settings.dashscope_openai_base_url,
                timeout=settings.request_timeout,
                max_retries=1,
            )
        return self._client

    @staticmethod
    def _usage(resp: Any) -> Dict[str, int]:
        u = getattr(resp, "usage", None)
        if not u:
            return {}
        return {
            "prompt_tokens": getattr(u, "prompt_tokens", 0) or 0,
            "completion_tokens": getattr(u, "completion_tokens", 0) or 0,
            "total_tokens": getattr(u, "total_tokens", 0) or 0,
        }

    async def chat(self, messages: List[Dict[str, Any]], **kw: Any) -> ChatResult:
        client = self._get_client()
        model = kw.get("model") or self.model_for("chat")
        extra_body: Dict[str, Any] = {}
        if kw.get("thinking"):
            extra_body["enable_thinking"] = True
        resp = await client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=kw.get("temperature", 0.4),
            max_tokens=kw.get("max_tokens", 1024),
            extra_body=extra_body or None,
        )
        return ChatResult(
            text=resp.choices[0].message.content or "",
            provider=self.name,
            model=model,
            usage=self._usage(resp),
        )

    async def reason(self, messages: List[Dict[str, Any]], **kw: Any) -> ChatResult:
        model = kw.get("model") or self.model_for("reason")
        try:
            return await self.chat(messages, thinking=True, model=model, **{k: v for k, v in kw.items() if k not in {"model", "thinking"}})
        except Exception:
            # Some models reject enable_thinking without streaming; fall back to plain.
            return await self.chat(messages, model=model)

    async def vision(self, messages: List[Dict[str, Any]], **kw: Any) -> ChatResult:
        client = self._get_client()
        model = kw.get("model") or self.model_for("vision")
        resp = await client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=kw.get("temperature", 0.2),
            max_tokens=kw.get("max_tokens", 1024),
        )
        return ChatResult(
            text=resp.choices[0].message.content or "",
            provider=self.name,
            model=model,
            usage=self._usage(resp),
        )

    async def embed(self, texts: List[str], **kw: Any) -> EmbedResult:
        client = self._get_client()
        model = kw.get("model") or self.model_for("embed")
        dim = int(kw.get("dim", 512))
        vectors: List[List[float]] = []
        # text-embedding-v3 accepts dimensions in {1024,768,512,...} (NOT 256).
        # Request a supported size; the gateway canonicalizes afterwards.
        req_dim = dim if dim in (1024, 768, 512, 384, 128, 64) else 512
        batch = 10
        total_tokens = 0
        for i in range(0, len(texts), batch):
            chunk = texts[i : i + batch]
            try:
                resp = await client.embeddings.create(
                    model=model, input=chunk, dimensions=req_dim, encoding_format="float"
                )
            except Exception:
                # Retry without the optional params for maximum compatibility.
                resp = await client.embeddings.create(model=model, input=chunk)
            vectors.extend([d.embedding for d in resp.data])
            u = self._usage(resp)
            total_tokens += u.get("total_tokens", 0)
        out_dim = len(vectors[0]) if vectors else req_dim
        return EmbedResult(
            vectors=vectors,
            dim=out_dim,
            provider=self.name,
            model=model,
            usage={"total_tokens": total_tokens},
        )

    async def moderate(self, text: str, **kw: Any) -> ModerationResult:
        # DashScope has no OpenAI-style moderation endpoint; classify via the LLM.
        client = self._get_client()
        model = kw.get("model") or self.model_for("moderate")
        prompt = (
            "You are a safety classifier. Reply with only 'SAFE' or 'UNSAFE: <reason>'. "
            f"Content:\n{text}"
        )
        resp = await client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0,
            max_tokens=32,
        )
        out = (resp.choices[0].message.content or "SAFE").strip().upper()
        flagged = out.startswith("UNSAFE")
        return ModerationResult(
            flagged=flagged,
            categories={"policy": flagged},
            scores={"policy": 0.9 if flagged else 0.02},
            provider=self.name,
            model=model,
            usage=self._usage(resp),
        )

    # --- media delegated to the native Alibaba Cloud DashScope REST helper --- #
    async def image(self, prompt: str, **kw: Any):
        from .alibaba_cloud import dashscope_text_to_image

        return await dashscope_text_to_image(prompt, **kw)

    async def video(self, prompt: str, **kw: Any):
        from .alibaba_cloud import dashscope_text_to_video

        return await dashscope_text_to_video(prompt, **kw)

    async def tts(self, text: str, **kw: Any):
        from .alibaba_cloud import dashscope_tts

        return await dashscope_tts(text, **kw)
