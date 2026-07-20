"""QWENFINITY Orchestrator routes — plan and run multi-agent assistive workflows."""

from __future__ import annotations

from fastapi import APIRouter

from ..orchestrator import orchestrator
from .schemas import OrchestrateRequest

router = APIRouter(prefix="/api/orchestrator", tags=["orchestrator"])


@router.get("/catalog")
async def catalog():
    return orchestrator.catalog()


@router.post("/plan")
async def plan(req: OrchestrateRequest):
    return await orchestrator.plan(req.goal)


@router.post("/run")
async def run(req: OrchestrateRequest):
    return await orchestrator.run(req.goal)
