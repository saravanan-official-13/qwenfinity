"""QWENFINITY Senate routes (Agent Society track)."""

from __future__ import annotations

from fastapi import APIRouter

from ..senate import ROLES, NEGOTIATION_PRESETS, negotiation, senate
from fastapi import HTTPException
from .schemas import DeliberateRequest, NegotiateRequest

router = APIRouter(prefix="/api/senate", tags=["senate"])


@router.get("/roles")
async def roles():
    return {"roles": [{"name": k, "lens": v["lens"]} for k, v in ROLES.items()]}


@router.post("/deliberate")
async def deliberate(req: DeliberateRequest):
    return await senate.deliberate(
        req.topic,
        context=req.context,
        rounds=req.rounds,
        roles=req.roles,
        scope=req.scope,
        ground_with_memory=req.ground_with_memory,
    )


@router.get("/negotiation_presets")
async def negotiation_presets():
    return {"presets": [{"key": k, **v} for k, v in NEGOTIATION_PRESETS.items()]}


@router.post("/negotiate")
async def negotiate(req: NegotiateRequest):
    if req.preset:
        preset = NEGOTIATION_PRESETS.get(req.preset)
        if not preset:
            raise HTTPException(status_code=400, detail=f"unknown preset '{req.preset}'")
        topic, party_a, party_b = preset["topic"], preset["party_a"], preset["party_b"]
    else:
        if not (req.topic and req.party_a and req.party_b):
            raise HTTPException(status_code=400, detail="provide a preset, or topic + party_a + party_b")
        topic = req.topic
        party_a = {"name": req.party_a.name, "objective": req.party_a.objective}
        party_b = {"name": req.party_b.name, "objective": req.party_b.objective}
    return await negotiation.negotiate(topic, party_a=party_a, party_b=party_b, rounds=req.rounds, scope=req.scope)
