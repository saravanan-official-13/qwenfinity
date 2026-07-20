"""QWENFINITY Cortex routes (MemoryAgent track)."""

from __future__ import annotations

from fastapi import APIRouter

from ..cortex import cortex
from .schemas import ConsolidateRequest, ForgetRequest, RecallBudgetedRequest, RecallRequest, RememberRequest

router = APIRouter(prefix="/api/cortex", tags=["cortex"])


@router.post("/remember")
async def remember(req: RememberRequest):
    item = await cortex.remember(
        req.text, scope=req.scope, kind=req.kind, importance=req.importance,
        source=req.source, metadata=req.metadata,
    )
    result = item.public()
    result["supersedes"] = item.metadata.get("supersedes", [])
    return result


@router.post("/recall")
async def recall(req: RecallRequest):
    hits = await cortex.recall(req.query, scopes=req.scopes, top_k=req.top_k, kinds=req.kinds)
    return {
        "query": req.query,
        "results": [
            {**it.public(), "score": round(score, 4), "signals": signals}
            for it, score, signals in hits
        ],
    }


@router.post("/recall_budgeted")
async def recall_budgeted(req: RecallBudgetedRequest):
    return await cortex.recall_budgeted(req.query, token_budget=req.token_budget, scopes=req.scopes)


@router.get("/contradictions")
async def contradictions():
    return {"contradictions": cortex.contradictions()}


@router.post("/forget")
async def forget(req: ForgetRequest):
    return cortex.forget(horizon_hours=req.horizon_hours, dry_run=req.dry_run)


@router.post("/consolidate")
async def consolidate(req: ConsolidateRequest):
    return await cortex.consolidate(req.scope, max_items=req.max_items)


@router.get("/stats")
async def stats():
    return cortex.stats()


@router.get("/all")
async def all_memories(scope: str = ""):
    return {"items": cortex.all(scope or None)}
