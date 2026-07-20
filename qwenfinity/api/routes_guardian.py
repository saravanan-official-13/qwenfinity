"""QWENFINITY Guardian routes — RAI moderation gate + token/cost governor."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from ..guardian import guardian

router = APIRouter(prefix="/api/guardian", tags=["guardian"])


class CheckRequest(BaseModel):
    text: str


@router.get("/governor")
async def governor():
    return guardian.governor()


@router.post("/check")
async def check(req: CheckRequest):
    return await guardian.check(req.text)
