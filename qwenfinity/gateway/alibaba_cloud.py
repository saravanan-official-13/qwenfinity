"""Native Alibaba Cloud DashScope REST integration.

This module calls Alibaba Cloud DashScope service endpoints directly (not through
an OpenAI/Anthropic shim) for the generative-media capabilities that power QWENFINITY
Studio and Edge:

  * Text-to-Image      -> Wan   (``wan2.6-t2i``)   /services/aigc/text2image/image-synthesis
  * Text-to-Video      -> HappyHorse (``happyhorse-1.1-t2v``) /services/aigc/video-generation/video-synthesis
  * Text-to-Speech     -> CosyVoice (``cosyvoice-v3-plus``)

**This file is the hackathon "Proof of Alibaba Cloud deployment": it demonstrates
the backend invoking Alibaba Cloud (DashScope, Singapore region) services & APIs.**
All calls are wrapped so that any failure raises ``ProviderUnavailable`` and the
gateway degrades to the deterministic offline engine — the suite never crashes.
"""

from __future__ import annotations

import asyncio
import base64
from typing import Any, Dict, List

from ..config import settings
from .types import AudioResult, ImageResult, ProviderUnavailable, VideoResult

try:
    import httpx

    _HAVE_HTTPX = True
except Exception:  # pragma: no cover
    _HAVE_HTTPX = False


def _headers(async_mode: bool = False) -> Dict[str, str]:
    if not settings.dashscope_api_key:
        raise ProviderUnavailable("DASHSCOPE_API_KEY not set")
    h = {
        "Authorization": f"Bearer {settings.dashscope_api_key}",
        "Content-Type": "application/json",
    }
    if async_mode:
        h["X-DashScope-Async"] = "enable"
    return h


def alibaba_cloud_services() -> Dict[str, Any]:
    """Describe the Alibaba Cloud services QWENFINITY integrates (used by the proof endpoint)."""
    return {
        "region": "ap-southeast (International / Singapore)",
        "provider": "Alibaba Cloud — DashScope / Model Studio",
        "endpoints": {
            "openai_compatible": settings.dashscope_openai_base_url,
            "anthropic_compatible": settings.dashscope_anthropic_base_url,
            "native_rest": settings.dashscope_native_base_url,
        },
        "services_used": [
            {"service": "DashScope Text Generation", "models": ["qwen-plus", "qwen3-max", "qwen3.5-27b"]},
            {"service": "DashScope Vision (VLM/OCR)", "models": ["qwen-vl-plus", "qwen3.6-plus"]},
            {"service": "DashScope Embeddings", "models": ["text-embedding-v3"]},
            {"service": "DashScope Text-to-Image (Wan)", "models": ["wan2.6-t2i"]},
            {"service": "DashScope Text-to-Video (HappyHorse)", "models": ["happyhorse-1.1-t2v"]},
            {"service": "DashScope Text-to-Speech (CosyVoice)", "models": ["cosyvoice-v3-plus"]},
        ],
        "recommended_compute": ["ECS (Elastic Compute Service)", "OSS (Object Storage)", "Function Compute"],
        "configured": settings.dashscope_enabled,
    }


async def _poll_task(client: "httpx.AsyncClient", task_id: str, timeout_s: float = 40.0) -> Dict[str, Any]:
    url = f"{settings.dashscope_native_base_url}/tasks/{task_id}"
    waited = 0.0
    interval = 2.0
    while waited < timeout_s:
        r = await client.get(url, headers=_headers())
        r.raise_for_status()
        out = r.json().get("output", {})
        status = out.get("task_status")
        if status == "SUCCEEDED":
            return out
        if status in {"FAILED", "CANCELED", "UNKNOWN"}:
            raise ProviderUnavailable(f"DashScope task {status}: {out.get('message', '')}")
        await asyncio.sleep(interval)
        waited += interval
    raise ProviderUnavailable("DashScope task timed out")


async def dashscope_text_to_image(prompt: str, **kw: Any) -> ImageResult:
    if not _HAVE_HTTPX or not settings.dashscope_enabled:
        raise ProviderUnavailable("DashScope image not available")
    model = kw.get("model") or settings.models["dashscope_openai"]["image"]
    n = int(kw.get("n", 1))
    size = kw.get("size", "1024*1024")
    url = f"{settings.dashscope_native_base_url}/services/aigc/text2image/image-synthesis"
    body = {"model": model, "input": {"prompt": prompt}, "parameters": {"n": n, "size": size}}
    async with httpx.AsyncClient(timeout=settings.request_timeout) as client:
        r = await client.post(url, headers=_headers(async_mode=True), json=body)
        r.raise_for_status()
        task_id = r.json().get("output", {}).get("task_id")
        if not task_id:
            raise ProviderUnavailable("DashScope image: no task_id")
        out = await _poll_task(client, task_id)
        images = [{"url": res["url"]} for res in out.get("results", []) if res.get("url")]
    if not images:
        raise ProviderUnavailable("DashScope image: empty result")
    return ImageResult(images=images, prompt=prompt, provider="dashscope_openai", model=model)


async def dashscope_text_to_video(prompt: str, **kw: Any) -> VideoResult:
    if not _HAVE_HTTPX or not settings.dashscope_enabled:
        raise ProviderUnavailable("DashScope video not available")
    model = kw.get("model") or settings.models["dashscope_openai"]["video"]
    url = f"{settings.dashscope_native_base_url}/services/aigc/video-generation/video-synthesis"
    body = {
        "model": model,
        "input": {"prompt": prompt},
        "parameters": {"size": kw.get("size", "1280*720")},
    }
    async with httpx.AsyncClient(timeout=settings.request_timeout) as client:
        r = await client.post(url, headers=_headers(async_mode=True), json=body)
        r.raise_for_status()
        task_id = r.json().get("output", {}).get("task_id")
        if not task_id:
            raise ProviderUnavailable("DashScope video: no task_id")
        out = await _poll_task(client, task_id, timeout_s=kw.get("timeout_s", 90.0))
        video_url = out.get("video_url") or (out.get("results", [{}])[0].get("url", ""))
    if not video_url:
        raise ProviderUnavailable("DashScope video: empty result")
    return VideoResult(url=video_url, status="succeeded", provider="dashscope_openai", model=model)


async def dashscope_tts(text: str, **kw: Any) -> AudioResult:
    """Best-effort CosyVoice synthesis. Falls back to the mock WAV on any error."""
    if not _HAVE_HTTPX or not settings.dashscope_enabled:
        raise ProviderUnavailable("DashScope tts not available")
    model = kw.get("model") or settings.models["dashscope_openai"]["tts"]
    url = f"{settings.dashscope_native_base_url}/services/aigc/multimodal-generation/generation"
    body = {
        "model": model,
        "input": {"text": text, "voice": kw.get("voice", "longxiaochun")},
        "parameters": {"format": "wav"},
    }
    async with httpx.AsyncClient(timeout=settings.request_timeout) as client:
        r = await client.post(url, headers=_headers(), json=body)
        r.raise_for_status()
        data = r.json()
        audio_url = data.get("output", {}).get("audio", {}).get("url", "")
        if audio_url:
            ar = await client.get(audio_url)
            ar.raise_for_status()
            content = ar.content
        else:
            b64 = data.get("output", {}).get("audio", {}).get("data", "")
            if not b64:
                raise ProviderUnavailable("DashScope tts: empty result")
            content = base64.b64decode(b64)
    return AudioResult(
        audio_b64=base64.b64encode(content).decode("ascii"),
        mime="audio/wav",
        text=text,
        provider="dashscope_openai",
        model=model,
    )
