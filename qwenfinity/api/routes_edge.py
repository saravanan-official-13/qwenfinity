"""QWENFINITY Edge routes (EdgeAgent track)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..edge import mesh
from .schemas import EdgeLinkRequest, EdgePerceiveRequest, EdgeRegisterRequest

router = APIRouter(prefix="/api/edge", tags=["edge"])


@router.get("/devices")
async def devices():
    return {"devices": mesh.list_devices()}


@router.get("/scenarios")
async def scenarios():
    return {"scenarios": mesh.scenarios()}


@router.post("/register")
async def register(req: EdgeRegisterRequest):
    dev = mesh.register(req.name, req.kind, site=req.site, modality=req.modality)
    return dev.describe()


@router.post("/link")
async def set_link(req: EdgeLinkRequest):
    if req.link not in ("online", "degraded", "offline"):
        raise HTTPException(status_code=400, detail="link must be online|degraded|offline")
    mesh.set_link(req.device_id, req.link)
    return {"device_id": req.device_id, "link": req.link}


@router.post("/perceive")
async def perceive(req: EdgePerceiveRequest):
    try:
        return await mesh.perceive(req.device_id, req.observation, link=req.link)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/sweep")
async def sweep():
    return await mesh.sweep(mesh.scenarios())


@router.get("/queue")
async def queue():
    return mesh.queue_status()


@router.post("/sync")
async def sync():
    return await mesh.sync()
