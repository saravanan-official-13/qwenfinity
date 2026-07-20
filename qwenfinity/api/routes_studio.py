"""QWENFINITY Studio routes (AI Showrunner track)."""

from __future__ import annotations

import mimetypes

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from ..studio import reel_studio, studio
from ..studio.reel import ReelSpec
from .schemas import ReelRequest, StudioRequest

router = APIRouter(prefix="/api/studio", tags=["studio"])


@router.get("/samples")
async def samples():
    return {"samples": studio.sample_briefs()}


@router.post("/produce")
async def produce(req: StudioRequest):
    return await studio.produce(
        req.brief,
        scenes=req.scenes,
        tone=req.tone,
        budget_tokens=req.budget_tokens,
        with_video=req.with_video,
        with_narration=req.with_narration,
    )


# ------------------------------ reels --------------------------------- #
@router.get("/reel/samples")
async def reel_samples():
    return {"samples": reel_studio.sample_topics()}


@router.post("/reel")
async def produce_reel(req: ReelRequest):
    spec = ReelSpec(
        topic=req.topic,
        script=req.script,
        aspect=req.aspect,
        voice=req.voice,
        language=req.language,
        max_segments=req.max_segments,
        budget_chars=req.budget_chars,
        footage_source=req.footage_source,
        with_bgm=req.with_bgm,
        ken_burns=req.ken_burns,
        fps=req.fps,
    )
    return await reel_studio.produce(spec)


@router.get("/reel/{reel_id}/manifest")
async def reel_manifest(reel_id: str):
    manifest = reel_studio.get_manifest(reel_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail="reel not found")
    return manifest


@router.get("/reel/{reel_id}/{filename}")
async def reel_media(reel_id: str, filename: str):
    path = reel_studio.media_path(reel_id, filename)
    if path is None:
        raise HTTPException(status_code=404, detail="media not found")
    media_type = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
    return FileResponse(str(path), media_type=media_type, filename=filename)
