"""QWENFINITY Autopilot routes (Autopilot Agent track)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..autopilot import autopilot
from .schemas import AutopilotResumeRequest, AutopilotStartRequest

router = APIRouter(prefix="/api/autopilot", tags=["autopilot"])


@router.get("/workflows")
async def workflows():
    return {"workflows": autopilot.catalog()}


@router.get("/runs")
async def runs():
    return {"runs": autopilot.list_runs()}


@router.get("/runs/{run_id}")
async def get_run(run_id: str):
    snap = autopilot.get(run_id)
    if snap is None:
        raise HTTPException(status_code=404, detail="run not found")
    return snap


@router.post("/start")
async def start(req: AutopilotStartRequest):
    try:
        return await autopilot.start(req.workflow, req.inputs)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/resume")
async def resume(req: AutopilotResumeRequest):
    try:
        return await autopilot.resume(req.run_id, req.decision)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
