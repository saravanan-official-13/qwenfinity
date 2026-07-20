"""Gateway / platform routes: health, telemetry, config, and the Alibaba Cloud proof."""

from __future__ import annotations

from fastapi import APIRouter

from ..common.telemetry import telemetry
from ..config import settings
from ..gateway import gateway
from ..gateway.alibaba_cloud import alibaba_cloud_services
from .schemas import ChatRequest

router = APIRouter(prefix="/api", tags=["platform"])


@router.get("/health")
async def health():
    return {"status": "ok", "service": "QWENFINITY", "gateway": gateway.health()}


@router.get("/telemetry")
async def get_telemetry(limit: int = 60):
    return {"summary": telemetry.summary(), "recent": telemetry.recent(limit)}


@router.post("/telemetry/reset")
async def reset_telemetry():
    telemetry.reset()
    return {"status": "reset"}


@router.get("/config")
async def config():
    return settings.masked()


@router.get("/proof/alibaba-cloud")
async def alibaba_cloud_proof():
    """Proof-of-Alibaba-Cloud endpoint.

    Returns the concrete Alibaba Cloud (DashScope, Singapore region) services and
    API endpoints the backend invokes. See ``qwenfinity/gateway/alibaba_cloud.py`` for
    the live REST calls to Wan / HappyHorse / CosyVoice and the OpenAI/Anthropic
    compatible chat endpoints.
    """
    return alibaba_cloud_services()


@router.post("/chat")
async def chat(req: ChatRequest):
    res = await (
        gateway.chat_text(req.prompt, system=req.system, module="playground")
        if not req.reason
        else gateway.reason(
            [{"role": "system", "content": req.system or "Think step by step."},
             {"role": "user", "content": req.prompt}],
            module="playground",
        )
    )
    return res.as_dict()
